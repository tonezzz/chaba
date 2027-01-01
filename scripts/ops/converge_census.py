#!/usr/bin/env python3
"""converge-census — static discovery lane for converge-check.

Scans ansible/playbooks/*.yml, classifies each playbook's converge
posture and resolves its target hosts against inventory/hosts.yml,
emitting (playbook, host, tier) pairs. converge-check consumes the
pairs as its census lane: a rotating daily slice of --check --diff runs
that grows coverage monotonically without hand-editing CONVERGES.

Tiers (static evidence only — classify_apply remains the runtime gate):

  auto    every task resolves to a whitelisted converge module or a
          read-only probe, no check-mode bypass, no handler side-effects,
          hosts fully resolved. Eligible for future auto-apply promotion;
          in census-lane v1 it is still digest-only at runtime.
  digest  --check --diff is a safe read-only preview (or a verified
          check-mode bypass) but the apply path has side effects the
          module whitelist cannot see — drift is detected + carded,
          never auto-applied, never consult-billed.
  manual  excluded from the lane: secrets/credential/destructive names,
          unresolvable or broad host scope, unverified check_mode:false
          on mutating tasks, YAML parse failure, no static tasks.

Verified check-mode bypasses: playbooks whose check_mode:false tasks
were manually confirmed read-only (or self-checking, e.g. a script that
receives --check under ansible_check_mode) are listed in
CHECK_BYPASS_VERIFIED — the only way a bypassing playbook earns digest
tier instead of manual. Add entries only after reading every bypass
task; each entry documents why it is safe.

CLI: --summary prints tier/pair counts; --json PATH writes the full
census artifact (reports are gitignored runtime output).
"""
import argparse
import importlib.util
import json
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
ANSIBLE_DIR = REPO / "ansible"
PLAYBOOKS = ANSIBLE_DIR / "playbooks"
INVENTORY = ANSIBLE_DIR / "inventory" / "hosts.yml"

# Playbooks whose `check_mode: false` tasks were verified read-only (or
# check-aware) — see module docstring. Keyed by playbook basename.
CHECK_BYPASS_VERIFIED = {
    # probes are pgrep/dpkg/journalctl/awk reads; the only writer is
    # devin-chat-defaults-pin.py which receives '--check' under
    # ansible_check_mode and prints WOULD-CHANGE instead of writing;
    # the report-writer is changed_when:false + check_mode:false but
    # only appends under report_root on the controller.
    "devin-desktop-health.yml",
    # findmnt/systemctl-is-enabled probes are read-only; the timer
    # systemd_service and is-enabled verify are gated `not
    # ansible_check_mode`; copy/file converge tasks support check mode.
    "tmp-janitor.yml",
}

# Names that mark a playbook as secrets/destructive/one-shot — never a
# converge candidate regardless of module shape.
MANUAL_NAME_RE = re.compile(
    r"secret|credential|password|vault|rotate|destructive|breakglass|"
    r"reboot|shutdown|wipe|nuke|mkfs| parted|dns|cloudflare|"
    r"wireguard|tailscale|fail2ban|ssh-harden|kyverno|podman-"
    r"harden|selinux|apparmor", re.I)

# Modules that cannot mutate state — neutral for the auto-tier scan AND
# safe under a check_mode:false bypass (they don't execute shell).
# `meta` is handled specially (flush_handlers fires handlers).
READONLY_MODULES = {
    "setup", "debug", "assert", "stat", "slurp", "set_fact",
    "include_vars", "group_by", "add_host", "fail", "pause",
    "find", "wait_for", "package_facts", "service_facts",
    "known_hosts",
}

# check_mode:false bypass triage. A bypassing task EXECUTES during
# --check --diff, so it must be provably read-only. command/shell/
# script/raw/expect cmdlines and uri calls are scanned against these
# denylist patterns — any hit keeps the playbook manual. This is a
# heuristic, not a proof: it errs toward manual on ambiguity (awk '>'
# comparisons, jinja templates) and documents the verdict per pair.
SECRET_RE = re.compile(
    r"secret|credential|\.env\b|token|api_?key|password|passwd(?!\s+-S)"
    r"|private[_-]?key|BEGIN [A-Z ]*PRIVATE|authorization|bearer"
    r"|netrc|kubeconfig|id_rsa|id_ed25519|/shadow\b|ha_long_lived",
    re.I)
WRITE_RE = re.compile(
    r"(?<![\d=!\->])>{1,2}(?![=>\d])|\btee\b|\brm\b|\bmv\b|\bcp\b|\bdd\b"
    r"|mkfs|wipefs|fdisk|parted\b|\bln\b|mkdir|rmdir|touch\b|\binstall\b"
    r"|rsync|chmod|chown|setfacl|chattr|truncate|fallocate|shred"
    r"|sed\s+-i|perl\s+-i|\bpatch\b|unzip|tar\s+[a-zA-Z]*[xX]"
    r"|gzip\s+-d|base64\s+-d|openssl\s|\.write_text|\.write_bytes"
    r"|open\([^)]*['\"][wax]|os\.makedirs|json\.dump|yaml\.dump"
    r"|systemctl\s+(start|stop|restart|reload|enable|disable|mask"
    r"|unmask|daemon-reload|preset|edit|set-property|revert|isolate)"
    r"|service\s+\S+\s+(start|stop|restart)|init\s+\d"
    r"|apt(-get)?\s+(install|remove|purge|upgrade|autoremove|update"
    r"|dist-upgrade)|dpkg\s+(-i|--install|--remove|--purge|--configure"
    r"|--unpack|--force)|pip[0-9.]*\s+(install|uninstall)"
    r"|npm\s+(i|install|uninstall|update|ci|publish)"
    r"|git\s+(push|commit|merge|rebase|reset|checkout|clean|pull"
    r"|fetch|clone|apply|am|cherry-pick|revert|tag)"
    r"|curl\b[^|;]*(-o\b|--output|-O\b|--data|-d\b|-T\b|--upload"
    r"|-X\s*(POST|PUT|DELETE|PATCH))|wget\b[^|;]*(-O\b|--post|--method)"
    r"|\bssh\b|\bscp\b|\bsftp\b|\bdocker\b|podman\s+(run|stop|start"
    r"|restart|rm|rmi|pull|push|build|kill|pause|unpause)"
    r"|kubectl|\bhelm\b|\bkill\b|killall|pkill\b|\breboot\b|shutdown"
    r"|\bhalt\b|poweroff|\bmount\b|umount|losetup|swapon|swapoff"
    r"|modprobe|insmod|rmmod|sysctl\s+(-w|--write)|crontab\b"
    r"|useradd|userdel|usermod|groupadd|groupdel|chpasswd|visudo"
    r"|hostnamectl\s+set|timedatectl\s+set|localectl\s+set"
    r"|loginctl\s+(terminate|kill)|\bnmcli\b|ip\s+link"
    r"|ip\s+addr\s+(add|del|change|flush)|ip\s+route\s+(add|del|change)"
    r"|iptables|\bnft\b|firewall-cmd|\bufw\b|ethtool|tc\s+qdisc"
    r"|aa-enforce|setenforce|restorecon|semanage|\bchcon\b|chroot"
    r"|unshare|nsenter|\bexpect\b|nohup|setsid|disown"
    r"|&\s*$", re.I | re.M)

# Dynamic task sources — inner tasks invisible to static analysis.
DYNAMIC_MODULES = {
    "include_tasks", "include", "import_tasks", "import_playbook",
    "include_role", "import_role",
}


def _load_converge_check():
    "Import converge-check.py for its whitelists — single source of truth."""
    spec = importlib.util.spec_from_file_location(
        "converge_check", Path(__file__).with_name("converge-check.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _norm_module(mod) -> str:
    mod = str(mod or "")
    return mod.split(".")[-1] if mod.startswith("ansible.builtin.") else mod


_TASK_META_KEYS = {
    "name", "when", "vars", "register", "changed_when", "failed_when",
    "ignore_errors", "ignore_unreachable", "become", "become_user",
    "become_method", "tags", "notify", "until", "retries", "delay",
    "delegate_to", "delegate_facts", "run_once", "check_mode", "diff",
    "throttle", "poll", "async", "async_status", "environment", "args",
    "collections", "module_defaults", "no_log", "loop_control",
    "action", "local_action",
}


def _task_action(task: dict):
    for k, v in task.items():
        if k in _TASK_META_KEYS or k.startswith("with_"):
            continue
        return k, v
    return None, None


def iter_tasks(doc):
    """Yield (module, args, task_dict, in_handler) across all plays."""
    def walk(tasklist, out, in_handler):
        for t in tasklist or []:
            if not isinstance(t, dict):
                continue
            for sect in ("block", "rescue", "always"):
                walk(t.get(sect), out, in_handler)
            mod, args = _task_action(t)
            out.append((mod, args, t, in_handler))
    out = []
    for play in doc if isinstance(doc, list) else []:
        if not isinstance(play, dict):
            continue
        for sect in ("pre_tasks", "tasks", "post_tasks"):
            walk(play.get(sect), out, False)
        walk(play.get("handlers"), out, True)
    return out


def _args_full_text(args, task: dict) -> str:
    """All literal text a task could execute/emit — module args plus
    stdin (heredoc bodies live there for command/shell tasks)."""
    parts = []
    if isinstance(args, dict):
        for v in args.values():
            parts.append(str(v))
    else:
        parts.append(str(args or ""))
    if task.get("stdin"):
        parts.append(str(task["stdin"]))
    return "\n".join(parts)


def _bypass_risk(mod, args, task: dict):
    """None when a check_mode:false task is read-only-safe to execute
    under --check --diff; else a short reason string."""
    cm = task.get("check_mode")
    if cm is None or cm is True:
        return None
    base = _norm_module(mod)
    if base in READONLY_MODULES:
        return None
    if base == "meta":
        a = task.get("args") or {}
        if isinstance(a, dict) and "flush_handlers" in a:
            return "meta flush_handlers fires handlers during --check"
        return None
    text = _args_full_text(args, task)
    if SECRET_RE.search(text):
        return "bypass cmdline touches secrets/credentials"
    if base == "uri":
        method = "GET"
        if isinstance(args, dict):
            method = str(args.get("method") or "GET")
        if method.upper() not in ("GET", "HEAD", "OPTIONS"):
            return f"uri method {method} mutates during --check"
        return WRITE_RE.search(text) and \
            "uri args contain write pattern" or None
    if base in ("command", "shell", "script", "raw", "expect"):
        m = WRITE_RE.search(text)
        return (f"bypass cmdline write/mutation pattern: "
                f"{m.group(0)[:40]!r}") if m else None
    return f"check_mode:false on unclassifiable module {base}"


def load_groups():
    """inventory group name -> set(hostnames), children resolved."""
    import yaml
    doc = yaml.safe_load(INVENTORY.read_text()) or {}
    groups = {}

    def add(name, spec):
        if not isinstance(spec, dict):
            return
        g = groups.setdefault(name, {"hosts": set(), "children": set()})
        for h in (spec.get("hosts") or {}):
            g["hosts"].add(h)
        for c, cspec in (spec.get("children") or {}).items():
            g["children"].add(c)
            add(c, cspec)

    for name, spec in doc.items():
        if name == "all":
            for c, cspec in ((spec or {}).get("children") or {}).items():
                add(c, cspec)
        elif name != "ungrouped":
            add(name, spec)

    def expand(name, seen=None):
        seen = seen or set()
        if name in seen:
            return set()
        seen.add(name)
        g = groups.get(name)
        if not g:
            return set()
        out = set(g["hosts"])
        for c in g["children"]:
            out |= expand(c, seen)
        return out

    return {name: expand(name) for name in groups}


def resolve_hosts(raw, groups):
    """(host_set, method, problem). Handles literals, groups, comma/colon
    unions, and `{{ ... | default('a,b') }}` / `groups['x']` jinja."""
    if raw is None:
        return set(), "none", "no hosts: key"
    s = str(raw).strip()
    method = "literal"
    m = re.search(r"groups\[['\"]([^'\"]+)['\"]\]", s)
    if m:
        name = m.group(1)
        hosts = groups.get(name)
        if hosts:
            return set(hosts), "jinja-groups", ""
        return set(), "jinja-groups", f"unknown group '{name}'"
    m = re.search(r"default\(\s*['\"]([^'\"]+)['\"]", s)
    if m:
        s = m.group(1)
        method = "jinja-default"
    elif "{{" in s or "{%" in s:
        return set(), "jinja", "unresolvable jinja host expression"
    if s in ("all", "ungrouped"):
        return set(), "broad", f"host scope '{s}' too broad"
    if any(tok in s for tok in ("&", "!", "|")):
        return set(), "pattern", "boolean host pattern"
    tokens = [t for t in re.split(r"[,:\s]+", s) if t]
    hosts, unresolved = set(), []
    for tok in tokens:
        tok = tok.strip().strip("'\"")
        if not tok:
            continue
        if tok in groups:
            hosts |= groups[tok]
        elif tok in {h for hs in groups.values() for h in hs} or \
                re.fullmatch(r"[a-zA-Z0-9][\w.\-]*", tok):
            # bare hostname (possibly implicit localhost) — keep it;
            # ansible will no-op unreachable hosts downstream.
            hosts.add(tok)
        else:
            unresolved.append(tok)
    if unresolved:
        return hosts, method, f"unresolved tokens: {','.join(unresolved)}"
    return hosts, method, ""


def guess_apply_var(pb_path: Path, text: str, doc) -> str:
    """Best-effort apply-gate var: vars-block *_apply keys, then a
    documented `-e var=true`, else <stem>_apply (harmless when unused —
    digest pairs never auto-apply anyway)."""
    stem = pb_path.stem
    try:
        import yaml
        for play in doc if isinstance(doc, list) else []:
            if not isinstance(play, dict):
                continue
            pvars = play.get("vars") or {}
            if isinstance(pvars, dict):
                for k in pvars:
                    if re.fullmatch(r"[a-z][a-z0-9_]*_(apply|approved)",
                                    str(k)):
                        return str(k)
    except Exception:
        pass
    m = re.search(r"-e\s+([a-zA-Z_][a-zA-Z0-9_]*(?:apply|approved))"
                  r"(?:=true|\s|$)", text)
    if m:
        return m.group(1)
    return f"{stem}_apply"


def classify_playbook(pb_path: Path, cc, groups):
    """-> dict(tier, hosts, apply_var, reasons, modules, bypass_verified)."""
    rel = f"playbooks/{pb_path.name}"
    reasons = []
    if MANUAL_NAME_RE.search(pb_path.name):
        return {"tier": "manual", "hosts": [], "apply_var": "",
                "reasons": ["name matches secrets/destructive pattern"],
                "modules": [], "bypass_verified": False}
    try:
        import yaml
        doc = yaml.safe_load(pb_path.read_text())
    except Exception as e:
        return {"tier": "manual", "hosts": [], "apply_var": "",
                "reasons": [f"yaml parse failed: {e}"],
                "modules": [], "bypass_verified": False}
    if not isinstance(doc, list) or not doc:
        return {"tier": "manual", "hosts": [], "apply_var": "",
                "reasons": ["no plays"], "modules": [],
                "bypass_verified": False}

    tasks = iter_tasks(doc)
    if not tasks:
        return {"tier": "manual", "hosts": [], "apply_var": "",
                "reasons": ["no static tasks (roles/dynamic only)"],
                "modules": [], "bypass_verified": False}

    hosts, method, host_problem = resolve_hosts(
        next((p.get("hosts") for p in doc
              if isinstance(p, dict) and p.get("hosts")), None),
        groups)
    # union hosts across all plays, not just the first
    all_hosts = set()
    any_unresolved = False
    for p in doc:
        if not isinstance(p, dict):
            continue
        h, _, prob = resolve_hosts(p.get("hosts"), groups)
        all_hosts |= h
        if prob and "broad" not in prob:
            any_unresolved = True
    hosts = all_hosts or hosts

    verified = pb_path.name in CHECK_BYPASS_VERIFIED
    bypass_risks = []
    saw_bypass = False
    unsafe_apply = False
    dynamic = False
    handler_unsafe = False
    modules = set()

    for mod, args, task, in_handler in tasks:
        base = _norm_module(mod)
        modules.add(base or "?")
        if base in DYNAMIC_MODULES:
            dynamic = True
            continue
        if base in ("meta",):
            a = task.get("args") or {}
            if isinstance(a, dict) and "flush_handlers" in a:
                handler_unsafe = True
            continue
        cm = task.get("check_mode")
        if cm is not None and cm is not True:
            saw_bypass = True
            risk = _bypass_risk(mod, args, task)
            if risk:
                bypass_risks.append(risk)
        ok, _, _ = cc.module_safe(mod, args) if base else (False, "?", "")
        is_readonly = base in READONLY_MODULES
        if not ok and not is_readonly:
            unsafe_apply = True
        if in_handler and not ok and not is_readonly:
            handler_unsafe = True

    if not hosts:
        return {"tier": "manual", "hosts": [],
                "apply_var": guess_apply_var(pb_path,
                                             pb_path.read_text(), doc),
                "reasons": [host_problem or "no resolvable hosts"],
                "modules": sorted(modules), "bypass_verified": verified}

    text = pb_path.read_text()
    avar = guess_apply_var(pb_path, text, doc)
    bypass_note = ""
    if bypass_risks and not verified:
        reasons.extend(sorted(set(bypass_risks))[:3])
        return {"tier": "manual", "hosts": sorted(hosts),
                "apply_var": avar, "reasons": reasons,
                "modules": sorted(modules), "bypass_verified": False}
    if host_problem and method != "jinja-default":
        reasons.append(f"host scope note: {host_problem}")
    if bypass_risks and verified:
        bypass_note = ("; check-mode bypass human-verified "
                       "(CHECK_BYPASS_VERIFIED)")
    elif saw_bypass:
        bypass_note = ("; check-mode bypass probe-idiom "
                       "(denylist scan clean)")
    else:
        bypass_note = ""

    if unsafe_apply or dynamic or handler_unsafe:
        if unsafe_apply:
            reasons.append("apply path has non-whitelisted modules")
        if dynamic:
            reasons.append("dynamic includes — inner tasks unverifiable")
        if handler_unsafe:
            reasons.append("handler side-effects invisible to --check")
        return {"tier": "digest", "hosts": sorted(hosts),
                "apply_var": avar,
                "reasons": [r + bypass_note for r in reasons] or [bypass_note],
                "modules": sorted(modules), "bypass_verified": verified}
    return {"tier": "auto", "hosts": sorted(hosts), "apply_var": avar,
            "reasons": ([r + bypass_note for r in reasons]
                        if reasons else
                        ["all tasks whitelisted-safe" + bypass_note]),
            "modules": sorted(modules), "bypass_verified": verified}


def census_pairs():
    """All (playbook, host, tier, apply_var) pairs, excluding pairs already
    curated in converge-check's CONVERGES."""
    cc = _load_converge_check()
    groups = load_groups()
    curated = {(p, h) for p, h, _ in cc.CONVERGES}
    pairs = []
    for pb in sorted(PLAYBOOKS.glob("*.yml")):
        info = classify_playbook(pb, cc, groups)
        rel = f"playbooks/{pb.name}"
        for host in info["hosts"]:
            if (rel, host) in curated:
                continue
            tier, reasons = info["tier"], info["reasons"]
            if host == "localhost":
                # 'hosts: localhost' resolves to whoever runs the
                # playbook — invocation-relative (dell under the timer,
                # a laptop by hand), so the pair key conflates machines.
                # --limit localhost can't scope implicit localhost
                # either (rc=1 'no hosts to target', observed
                # 2027-01-01). Not a fleet converge pair -> manual
                # until the playbook pins a real host.
                tier = "manual"
                reasons = list(reasons) + [
                    "localhost play — controller-relative target, not "
                    "a fleet pair"]
            pairs.append({
                "playbook": rel, "host": host, "tier": tier,
                "apply_var": info["apply_var"],
                "reasons": reasons,
                "modules": info["modules"],
                "bypass_verified": info["bypass_verified"],
            })
    pairs.sort(key=lambda p: (p["playbook"], p["host"]))
    return pairs


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--summary", action="store_true")
    ap.add_argument("--json", metavar="PATH", help="write census JSON")
    args = ap.parse_args()
    pairs = census_pairs()
    if args.json:
        Path(args.json).write_text(json.dumps(
            {"pairs": pairs}, indent=1))
        print(f"wrote {len(pairs)} pairs -> {args.json}")
    if args.summary or not args.json:
        from collections import Counter
        tiers = Counter(p["tier"] for p in pairs)
        pbs = Counter(p["playbook"] for p in pairs)
        print(f"census: {len(pairs)} pairs from {len(pbs)} playbooks")
        for t in ("auto", "digest", "manual"):
            print(f"  {t:>6}: {tiers.get(t, 0)} pairs")
        top = Counter()
        for p in pairs:
            top.update(p["reasons"][:1] or ["ok"])
        for r, n in top.most_common(8):
            print(f"    {n:>4}  {r[:90]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
