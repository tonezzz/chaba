#!/usr/bin/env python3
"""managed-coverage — ssot.audit.hosts.yml expected_services -> owning
artifact gate (card audit-managed-coverage-verify / AUD-1831).

Motivation: audit-fleet-services verifies expected units are present and
in the right state, but nothing asserts the unit is *managed* — i.e. that
some repo artifact can converge or detect drift on it. The 2026-12-05 jev
relocation cataloguing found idc03 jevos.service declared
(expected_state: active) with no ansible/files unit and no owning
playbook: state-checkable but not convergeable.

For every expected_services entry this gate resolves the unit name to an
owning artifact:

  a) rendered ssot.jobs.yml unit — render_host() output for the host
     (covers <job>.service/.timer and chaba-jobs.* dispatcher units);
  b) ansible/files/<host>/ (or ansible/systemd, ansible/templates,
     ansible/roles/*/templates, ansible/playbooks/templates) file whose
     basename — or quadlet stem (.container/.pod -> .service etc.) or
     .j2-stripped name — is referenced by ansible/inventory yaml;
  c) stacks/<host>/ (or stacks global dirs) unit/quadlet/template file
     referenced the same way — deploy-litellm-gateway.yml and friends
     source units from stacks/, not ansible/files;
  d) playbook-deployed: the unit name appears as the trailing segment of
     a `dest:`/`path:` value inside a play whose `hosts:` pattern
     resolves (via the inventory groups + ssot_key_map) to this audit
     host — covers inline `content:` units and src-name != unit-name
     templates (ai-hub-page-dump.service);
  e) explicit escape hatch: the audit entry carries `managed: false` or
     a truthy `unmanaged_reason:` — intentionally hand-managed.

Uncovered entries are WARN, never FAIL, by default: the fleet has a
legitimate unmanaged tail (vendor units, hand-installed helpers, macOS
LaunchDaemons) and the gate's job is visibility. `--strict` promotes
uncovered entries to FAIL for a future flip once the tail is marker-
cleaned.

Read-only: parses repo yaml + renders jobs in memory; no host probes,
no mutations. Phase-2 of scripts/ops/ansible-audit-board.sh.

Usage:
    python3 scripts/ops/managed-coverage.py [--repo ROOT] [--strict]
        [--json]
"""

import argparse
import fnmatch
import importlib.util
import json
import re
import sys
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[2]
SSOT_DIR = "docs/ssot/infrastructure"
AUDIT_SSOT = SSOT_DIR + "/ssot.audit.hosts.yml"
JOBS_SSOT = SSOT_DIR + "/ssot.jobs.yml"
ANSIBLE_DIR = "ansible"

# Unit-name suffixes an expected_services `name` may carry. Entries
# without one (transient scopes, launchd labels, bare ids) get candidate
# names with these suffixes appended when matching artifacts.
UNIT_SUFFIXES = (
    ".service", ".timer", ".socket", ".path", ".scope", ".mount",
    ".automount", ".swap", ".slice", ".target", ".device",
)
_NAME_HAS_SUFFIX = re.compile(
    r"\.(service|timer|socket|path|scope|mount|automount|swap|slice|"
    r"target|device|container|volume|network|pod|image|build)$")

# Podman quadlet file suffix -> generated unit suffix. Only the
# service-producing quadlets can satisfy a .service/.timer expectation;
# volume/network/image/build units match their own suffix via the
# generic produced-name path below.
QUADLET_SUFFIXES = {
    ".container": ".service",
    ".pod": ".service",
    ".build": ".service",
    ".volume": ".volume",
    ".network": ".network",
    ".image": ".image",
}

# yaml keys whose string values are deployment *targets* (the unit lands
# at this path). `name:`/`service`-module args are deliberately excluded
# so `systemd: name=foo.service` state-touches don't count as ownership.
DEPLOY_KEYS = {"dest", "path"}

# Artifact file extensions worth indexing. Anything else under the
# scanned roots (scripts, configs, READMEs) cannot produce a unit.
ARTIFACT_SUFFIXES = UNIT_SUFFIXES + tuple(QUADLET_SUFFIXES) + (".j2",)

# ansible/files/<dir> names that are not audit host keys map through the
# inventory->audit key map (tony-macbook -> macbook); dirs matching no
# host at all (mcp-scripts) fall back to the global pool.


def _load_yaml(path: Path):
    with open(path, encoding="utf-8") as fh:
        return yaml.safe_load(fh) or {}


def _finding(findings, severity, check, subject, detail):
    findings.append({"severity": severity, "check": check,
                     "subject": subject, "detail": detail})


def _load_module(name, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


# ---------------------------------------------------------------------------
# ansible yaml token harvest — proves a playbook/role/inventory references
# an artifact name (unit lists, src paths, dest paths, quadlet names).
# ---------------------------------------------------------------------------

def _add_token(tokens, s):
    tokens.add(s)
    for seg in re.split(r"[\s/'\"`]+", s):
        seg = seg.strip(".,;:()[]{}<>")
        if seg:
            tokens.add(seg)


def _walk_strings(node, fn):
    if isinstance(node, str):
        fn(node)
    elif isinstance(node, dict):
        for k, v in node.items():
            if isinstance(k, str):
                fn(k)
            _walk_strings(v, fn)
    elif isinstance(node, list):
        for v in node:
            _walk_strings(v, fn)


def collect_yaml_tokens(repo: Path):
    """Every scalar string under ansible/ + stacks/ yaml, tokenized on
    whitespace and path separators. Used as 'referenced by a playbook'
    evidence for file artifacts."""
    tokens = set()
    files = []
    for base in (repo / ANSIBLE_DIR, repo / "stacks"):
        if not base.is_dir():
            continue
        for p in base.rglob("*"):
            if p.suffix in (".yml", ".yaml") and "archive" not in p.parts:
                files.append(p)
    for p in sorted(files):
        try:
            doc = _load_yaml(p)
        except yaml.YAMLError:
            continue
        _walk_strings(doc, lambda s: _add_token(tokens, s))
    return tokens


# ---------------------------------------------------------------------------
# Artifact index — unit-name -> owning file, per audit host key.
# ---------------------------------------------------------------------------

def _produced_unit_name(path: Path) -> str:
    """Unit name a repo file produces when deployed:
    foo.service -> foo.service; foo.service.j2 -> foo.service;
    foo.container -> foo.service (quadlet); foo.timer.j2 -> foo.timer."""
    name = path.name
    if name.endswith(".j2"):
        return name[:-3]
    if path.suffix in QUADLET_SUFFIXES:
        return path.stem + QUADLET_SUFFIXES[path.suffix]
    return name


def _iter_artifact_files(repo: Path):
    """Yield (audit_host_key|None-for-global, Path, kind)."""
    files_dir = repo / ANSIBLE_DIR / "files"
    if files_dir.is_dir():
        for d in sorted(files_dir.iterdir()):
            if not d.is_dir():
                continue
            kind = "ansible/files"
            for f in sorted(d.rglob("*")):
                if f.is_file() and f.suffix in ARTIFACT_SUFFIXES:
                    yield d.name, f, kind
    for root, kind in (
        ("ansible/systemd", "ansible/systemd"),
        ("ansible/templates", "ansible/templates"),
        ("ansible/playbooks/templates", "ansible/playbooks/templates"),
    ):
        base = repo / root
        if base.is_dir():
            for f in sorted(base.rglob("*")):
                if f.is_file() and f.suffix in ARTIFACT_SUFFIXES:
                    yield None, f, kind
    roles_tpl = repo / ANSIBLE_DIR / "roles"
    if roles_tpl.is_dir():
        for f in sorted(roles_tpl.rglob("templates/*")):
            if f.is_file() and f.suffix in ARTIFACT_SUFFIXES:
                yield None, f, "ansible/roles templates"
    stacks = repo / "stacks"
    if stacks.is_dir():
        for d in sorted(stacks.iterdir()):
            if not d.is_dir():
                continue
            for f in sorted(d.rglob("*")):
                if f.is_file() and f.suffix in ARTIFACT_SUFFIXES:
                    yield d.name, f, "stacks"


def build_artifact_index(repo: Path, tokens, audit_map):
    """-> {audit_host_key: {unit_name: (relpath, kind)}}.

    A file counts as an owning artifact only when ansible/inventory yaml
    references its basename or produced unit name — an unreferenced file
    under files/ or stacks/ is not deployed by anything."""
    index = {}

    def register(hkey, path, kind):
        produced = _produced_unit_name(path)
        if path.name not in tokens and produced not in tokens:
            return
        slot = index.setdefault(hkey, {})
        slot.setdefault(produced, (str(path.relative_to(repo)), kind))

    for dir_name, path, kind in _iter_artifact_files(repo):
        # dir_name is an inventory-style name (or a non-host pool dir);
        # resolve to the audit host key, falling back to global.
        hkey = audit_map.get(dir_name, dir_name) if dir_name else None
        if hkey is None:
            targets = "__global__"
        else:
            targets = hkey
        # global pool entries register lazily per audit host below
        if targets == "__global__":
            index.setdefault("__global__", {})
            produced = _produced_unit_name(path)
            if path.name in tokens or produced in tokens:
                index["__global__"].setdefault(
                    produced, (str(path.relative_to(repo)), kind))
        else:
            register(hkey, path, kind)
    return index


# ---------------------------------------------------------------------------
# Playbook deploy-target evidence — `dest:`/`path:` scalars per resolved
# host set. Covers units written inline (copy content:) or templated
# from a differently-named source.
# ---------------------------------------------------------------------------

def _collect_deploy_dests(node, out):
    if isinstance(node, dict):
        for k, v in node.items():
            if k in DEPLOY_KEYS and isinstance(v, str):
                out.append(v)
            _collect_deploy_dests(v, out)
    elif isinstance(node, list):
        for v in node:
            _collect_deploy_dests(v, out)


def _resolve_segment(seg, groups, universe):
    seg = seg.strip()
    if not seg:
        return set()
    if seg == "all":
        return set(universe)
    if seg in groups:
        return set(groups[seg])
    if seg in universe:
        return {seg}
    if any(c in seg for c in "*?["):
        out = set()
        for name in set(universe) | set(groups):
            if fnmatch.fnmatchcase(name, seg):
                out |= (set(groups[name]) if name in groups
                        else {name} if name in universe else set())
        return out
    return set()


def resolve_play_hosts(pattern, play_vars, groups, universe):
    """Ansible hosts pattern -> set of inventory hostnames (best effort:
    jinja vars resolve via play vars then default() literals; ':' splits
    union base with !/& modifiers; ',' separates alternative patterns)."""
    pat = str(pattern).strip()
    if "{{" in pat or "{%" in pat:
        var = re.search(r"\{\{\s*([A-Za-z_][\w.]*)", pat)
        resolved = None
        if var:
            v = play_vars.get(var.group(1))
            if isinstance(v, str):
                resolved = v
            elif isinstance(v, (list, tuple)):
                resolved = ",".join(str(x) for x in v)
        if resolved is None:
            default = re.findall(r"default\(\s*['\"]([^'\"]+)['\"]", pat)
            resolved = default[-1] if default else None
        if resolved is None:
            return set()
        pat = resolved.strip()
    hosts = set()
    for item in pat.split(","):
        item = item.strip()
        if not item:
            continue
        segs = item.split(":")
        base = _resolve_segment(segs[0], groups, universe)
        cur = set(base)
        for seg in segs[1:]:
            seg = seg.strip()
            if seg.startswith("!"):
                cur -= _resolve_segment(seg[1:], groups, universe)
            elif seg.startswith("&"):
                cur &= _resolve_segment(seg[1:], groups, universe)
            else:
                cur |= _resolve_segment(seg, groups, universe)
        hosts |= cur
    return hosts


def collect_playbook_dests(repo: Path, groups, universe, audit_map):
    """-> {audit_host_key: {dest_string}} for every play whose hosts
    pattern resolves to that host. Playbook fragments under tasks/ and
    vars/ carry no hosts: pattern and are skipped here (their strings
    still feed collect_yaml_tokens for tier-b file evidence)."""
    out = {}
    pb_dir = repo / ANSIBLE_DIR / "playbooks"
    if not pb_dir.is_dir():
        return out
    for p in sorted(pb_dir.rglob("*.yml")):
        if "archive" in p.parts:
            continue
        try:
            doc = _load_yaml(p)
        except yaml.YAMLError:
            continue
        plays = doc if isinstance(doc, list) else [doc]
        for play in plays:
            if not isinstance(play, dict) or "hosts" not in play:
                continue
            play_vars = play.get("vars") or {}
            inv_hosts = resolve_play_hosts(play["hosts"], play_vars,
                                           groups, universe)
            dests = []
            _collect_deploy_dests(play, dests)
            if not dests:
                continue
            for inv_h in inv_hosts:
                akey = audit_map.get(inv_h, inv_h)
                out.setdefault(akey, set()).update(dests)
    return out


def _name_candidates(name):
    """Unit names an expected_services entry can resolve to."""
    cands = {name}
    if name and not _NAME_HAS_SUFFIX.search(name):
        cands |= {name + s for s in
                  (".service", ".timer", ".socket", ".path", ".scope")}
    return cands


def _deploy_hit(dests, candidates):
    """True when a deploy dest ends with the unit name (path segment)."""
    for d in dests:
        d = d.strip().rstrip("/")
        tail = d.rsplit("/", 1)[-1]
        for c in candidates:
            if d == c or tail == c or d.endswith("/" + c):
                return d
    return None


# ---------------------------------------------------------------------------
# Driver
# ---------------------------------------------------------------------------

def _load_parity(repo: Path):
    return _load_module(
        "ssot_inventory_parity",
        repo / "scripts" / "ansible" / "ssot-inventory-parity.py")


def run(repo: Path, strict=False):
    findings = []
    repo = Path(repo)
    par = _load_parity(repo)

    audit = _load_yaml(repo / AUDIT_SSOT)
    audit_hosts = audit.get("hosts") or {}

    # inventory model + canonical inventory->audit key map (reused from
    # the parity gate so host-pattern resolution speaks the same names)
    inv_path = repo / ANSIBLE_DIR / "inventory" / "hosts.yml"
    groups, host_entries, _ = par.parse_inventory(inv_path)
    _, universe, _ = par.managed_hosts(groups, host_entries)
    audit_map = {}
    for _origin, name, m in par.collect_key_maps(repo):
        if par.MAP_TARGETS.get(name) == "ssot.audit.hosts.yml":
            audit_map = m

    tokens = collect_yaml_tokens(repo)
    artifacts = build_artifact_index(repo, tokens, audit_map)
    global_pool = artifacts.pop("__global__", {})
    for hk in audit_hosts:
        merged = dict(global_pool)
        merged.update(artifacts.get(hk, {}))
        artifacts[hk] = merged

    playbook_dests = collect_playbook_dests(repo, groups, universe,
                                            audit_map)

    # (a) rendered ssot.jobs.yml units
    rj_path = repo / "scripts" / "render-jobs.py"
    jobs_units = {}
    if rj_path.is_file():
        rj = _load_module("render_jobs_mc", rj_path)
        man = rj.load_manifest(str(repo / JOBS_SSOT))
        errs = rj.validate(man)
        if errs:
            for e in errs:
                _finding(findings, "FAIL", "manifest", "ssot.jobs.yml", e)
        else:
            for jhost in (man.get("config") or {}).get("repo") or []:
                akey = jhost.replace("_", "-")
                for unit in rj.render_host(man, jhost):
                    jobs_units.setdefault(akey, set()).add(unit)
    else:
        _finding(findings, "WARN", "manifest", "render-jobs.py",
                 "renderer not found — jobs-rendered coverage skipped")

    n_ok = n_warn = n_fail = 0
    for hkey, block in sorted(audit_hosts.items()):
        if not isinstance(block, dict):
            continue
        if block.get("retired"):
            continue
        entries = block.get("expected_services") or []
        if not entries:
            continue
        aa = artifacts.get(hkey, {})
        ju = jobs_units.get(hkey, set())
        pd = playbook_dests.get(hkey, set())
        for svc in entries:
            if not isinstance(svc, dict):
                continue
            name = svc.get("name") or ""
            if not name:
                continue
            cands = _name_candidates(name)
            subj = f"{hkey}/{name}"
            hit = next((c for c in cands if c in ju), None)
            if hit:
                _finding(findings, "OK", "managed-coverage", subj,
                         f"rendered ssot.jobs.yml unit '{hit}'")
                n_ok += 1
                continue
            hit = next((c for c in cands if c in aa), None)
            if hit:
                rel, kind = aa[hit]
                _finding(findings, "OK", "managed-coverage", subj,
                         f"{kind} artifact {rel} -> '{hit}'")
                n_ok += 1
                continue
            dhit = _deploy_hit(pd, cands)
            if dhit:
                _finding(findings, "OK", "managed-coverage", subj,
                         f"playbook deploy target '{dhit}' "
                         f"(inline/template unit)")
                n_ok += 1
                continue
            if svc.get("managed") is False or svc.get("unmanaged_reason"):
                _finding(findings, "OK", "managed-coverage", subj,
                         "explicit unmanaged marker "
                         f"(managed={svc.get('managed')!r}, "
                         f"unmanaged_reason={svc.get('unmanaged_reason')!r})")
                n_ok += 1
                continue
            sev = "FAIL" if strict else "WARN"
            _finding(findings, sev, "managed-coverage", subj,
                     "no owning artifact — not a ssot.jobs.yml render, "
                     "not an ansible/files|systemd|templates|roles|stacks "
                     "file referenced by playbooks, not a playbook "
                     "dest/path target, and no managed:false/"
                     "unmanaged_reason marker")
            if strict:
                n_fail += 1
            else:
                n_warn += 1
    return findings


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--repo", default=str(REPO),
                    help="repo root (default: this checkout)")
    ap.add_argument("--strict", action="store_true",
                    help="promote uncovered expected_services entries "
                         "from WARN to FAIL")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    try:
        findings = run(Path(args.repo), strict=args.strict)
    except FileNotFoundError as e:
        print(f"managed-coverage: missing repo file: {e}",
              file=sys.stderr)
        return 2

    if args.json:
        print(json.dumps(findings, indent=2))
    else:
        for f in findings:
            if f["severity"] == "OK":
                continue
            print(f"{f['severity']:4} {f['check']:18} {f['subject']}: "
                  f"{f['detail']}")
        n_fail = sum(1 for f in findings if f["severity"] == "FAIL")
        n_warn = sum(1 for f in findings if f["severity"] == "WARN")
        n_ok = sum(1 for f in findings if f["severity"] == "OK")
        print(f"=== managed-coverage: {n_ok} ok, {n_warn} warn, "
              f"{n_fail} fail ===")
    return 1 if any(f["severity"] == "FAIL" for f in findings) else 0


if __name__ == "__main__":
    sys.exit(main())
