#!/usr/bin/env python3
"""runner-fleet-health — dispatch-host bootstrap audit -> kanban cards.

Probes every dispatch-capable host in ssot.kanban.yml runner_fleet and
writes/updates `runner-auto-<host>` cards so a provisioning gap becomes
tracked work instead of a stranded dispatch. Mirrors cms-auto-health /
gev-auto-health's lifecycle:

  violation      -> column=review, note = failing checks (incident log)
  recovers       -> column=done, note records the recovery time
  host leaves    -> its card auto-closes (ghost sweep)
  open >= 12h    -> priority bumped to high
  green fleet    -> no cards, silent

Checks per host (card runner-bootstrap-check — each maps to a real
stranding):
  git-identity       user.name+user.email resolvable — dispatch commits
                     need it (idc03: checkpoint+auto-merge failed)
  clone-*            ~/CascadeProjects/chaba exists, has .git, is not
                     >MAX_BEHIND commits behind origin/master (mn01 ghost
                     checkout; idc01 was 860 behind)
  remote-*           chaba's origin is fetchable; when it's fetch-only
                     (https, no push creds — by design) the merge-sweep
                     salvage path is probed: `git ls-remote <host>:<path>`
                     from here (runner branches are fetched over tailnet
                     ssh by merge-sweep, not pushed)
  push-probe         `git push --dry-run` per dispatch repo checkout —
                     the runner-push-cred-gap ground truth: remote URL
                     shape says nothing about credential scope (ADA-0673's
                     chaba-only deploy key looked pushable). Probe result
                     is audited against the host's declared push:<repo>
                     labels both ways (false label = violation, unlabeled
                     capability = note), and feeds queue_satisfiability —
                     a queued dispatch card is unsatisfiable when no host
                     can push its repo.
  runner-agent-*     ~/.local/bin/runner-agent exists, parses, matches
                     the repo copy (installed copies drift — mn01 ran a
                     stale devin-dispatch missing DEVIN_MODEL passthrough)
  dispatch-repos-*   runner-agent's dr_module() resolution finds a
                     dispatch_repos that imports AND has close_out +
                     close_out_notes (idc01 AttributeError crash-loop)
  devin-cli          a devin binary resolves via devin-dispatch.sh's
                     order (PATH -> ~/.local/bin -> bundled desktop)

Runs inside kanban-sync.sh's tick on tony-dell (writes into its detached
worktree; committing is the wrapper's job). Remote probes ride one
`ssh <host> python3 -` per host — stdlib only, no yaml on the runner.

Env: CHABA_REPO, RUNNER_FLEET_HOSTS (override fleet parse),
     RUNNER_FLEET_MAX_BEHIND (default 200), RUNNER_FLEET_SKIP_SSH=1
     (probe everything locally — dev/debug).
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
import card_io

def _act(card: dict) -> dict:
    """card['action'] read accessor — schema says dict, but marker cards
    carry scalars ('spec-review'). Returns {} for non-dict WITHOUT
    writing, so read-only passes don't stamp action:{} onto cards."""
    a = card.get("action")
    return a if isinstance(a, dict) else {}

REPO = Path(os.environ.get(
    "CHABA_REPO", str(Path(__file__).resolve().parents[2])))
CARDS = REPO / "docs" / "ssot" / "kanban" / "cards"
KANBAN_SSOT = REPO / "docs" / "ssot" / "kanban" / "ssot.kanban.yml"

HOST = os.uname().nodename
MAX_BEHIND = int(os.environ.get("RUNNER_FLEET_MAX_BEHIND", "200"))
ESCALATE_H = 12
SSH_TIMEOUT = 120          # probe includes one git fetch on the host
FALLBACK_HOSTS = ["tony-dell", "tony-omen", "idc02", "idc03",
                  "mn01", "con01", "kk-mac"]
# One host grammar for the whole audit. con01 (VPS) and kk-mac (macOS)
# joined the declared fleet after this regex was written; omitting them
# made the audit silently blind to both (OPS-1406). Restored after
# commit 4af10b4c5c accidentally reverted the original fix.
FLEET_HOST_RE = re.compile(
    r"\b(tony-[\w-]+|idc\d+|mn\d+|con\d+|kk-[\w-]+)\s*:")
NO_DEVIN_RE = re.compile(
    r"no devin CLI|devin executor stays Linux-only", re.I)
# kk-mac's runner-agent runs under /opt/homebrew/bin/python3 (launchd
# ProgramArguments); the SSH default `python3` is macOS 3.9 and cannot
# import dispatch_repos.py's PEP 604 annotations. Probe with the same
# interpreter the runner uses, not the shell's default.
PROBE_PYTHON = {"kk-mac": "/opt/homebrew/bin/python3"}

# repo-side reference copies; installed drift is checked against these
REFS = {
    "runner_agent": REPO / "scripts" / "board" / "runner-agent.py",
    "devin_dispatch": REPO / "scripts" / "devin" / "devin-dispatch.sh",
    "dispatch_repos": REPO / "scripts" / "board" / "dispatch_repos.py",
}
CANON_REPOS_CONF = REPO / "scripts" / "devin" / "dispatch-repos.conf"


def conf_entries(path: Path) -> dict:
    """repos.conf -> {name: branch}; comments/#-suffixes stripped."""
    ents = {}
    try:
        for ln in path.read_text().splitlines():
            ln = ln.split("#", 1)[0].strip()
            if ln:
                p = ln.split()
                ents[p[0]] = p[2] if len(p) > 2 else "master"
    except Exception:
        pass
    return ents

HELP = {
    "unreachable":
        "ssh <host> fails — the runner can't be probed, claimed, or "
        "salvaged. Check tailscale + sshd + the key on the host.",
    "git":
        "git itself is missing/broken on the host — apt install git "
        "before anything else can work.",
    "git-identity":
        "ssh <host> 'git config --global user.name Devin; git config "
        "--global user.email 158243242+devin-ai-integration[bot]"
        "@users.noreply.github.com' (the 2026-10-09 fleet convention).",
    "clone-missing":
        "ssh <host> 'git clone https://github.com/tonezzz/chaba.git "
        "~/CascadeProjects/chaba' — it backs dispatch_repos imports and "
        "is the default dispatch repo.",
    "clone-no-git":
        "Directory exists but isn't a repo (mn01 ghost-checkout "
        "pattern). Move it aside and reclone.",
    "clone-stale":
        "ssh <host> 'git -C ~/CascadeProjects/chaba pull --ff-only' — "
        "stale clones crash runner-agent on missing dispatch_repos "
        "helpers (idc01, 860 behind).",
    "clone-fetch":
        "git fetch origin fails on the host — check egress/DNS to "
        "github.com from <host>.",
    "remote-push":
        "Clone's origin is fetch-only AND `git ls-remote <host>:<path>` "
        "fails from tony-dell — neither runner-push nor merge-sweep "
        "salvage can land its session branches.",
    "runner-agent":
        "Usually self-heals within one chaba-repo-sync tick "
        "(sync-runner-tools.sh via git-safe-pull). Manual: scp "
        "scripts/board/runner-agent.py <host>:~/.local/bin/runner-agent "
        "&& ssh <host> chmod +x ~/.local/bin/runner-agent",
    "devin-dispatch":
        "Usually self-heals within one chaba-repo-sync tick "
        "(sync-runner-tools.sh via git-safe-pull). Manual: scp "
        "scripts/devin/devin-dispatch.sh <host>:~/.local/bin/"
        "devin-dispatch && ssh <host> chmod +x ~/.local/bin/"
        "devin-dispatch",
    "tool-pin":
        "A deployed tool's sha differs from the pin read from "
        "origin/master (scripts/devin/runner-tooling.manifest.json). "
        "Refresh the checkout FIRST (git -C ~/CascadeProjects/chaba "
        "pull --ff-only), then run scripts/devin/sync-runner-tools.sh. "
        "If the checkout matches the pin but the install does not, the "
        "sync was skipped — check the sync-runner-tools journal line "
        "(dirty source / no pin / never-downgrade). Do not edit the "
        "manifest on a host; bump it in the same commit as the tool.",
    "dispatch-repos":
        "Refresh ~/CascadeProjects/chaba on the host (pull --ff-only) — "
        "runner-agent imports dispatch_repos.py from that checkout.",
    "devin-cli":
        "Install the devin CLI on the host or keep it out of the "
        "dispatch-capable fleet (runner_fleet in ssot.kanban.yml).",
    "repo-checkout":
        "A declared dispatch repo checkout is missing/.git-less on the "
        "host — reclone it or drop it from that host's repos.conf.",
    "push-label-false":
        "RUNNER_LABELS declares push:<repo> but `git push --dry-run` "
        "fails in the checkout — the label lies about the credential "
        "scope (runner-push-cred-gap). Remove the label or fix the key.",
    "no-push-creds":
        "A dispatch runner that can't push ANY repo only strands "
        "branches (relay salvages them, but the host is a liability). "
        "Give it a push-capable deploy key per repo and declare "
        "push:<repo> in RUNNER_LABELS, or drop it from the fleet.",
    "local-bin":
        "A ~/.local/bin script declared in the deploys section of "
        "scripts/devin/runner-tooling.manifest.json (catalog v2, "
        "OPS-3151; formerly local-bin-deploys.manifest.json) differs "
        "from its repo source "
        "at origin/master (or a required deploy is missing). Converge "
        "via the entry's deploy path — the ansible playbook for "
        "ansible-managed entries, or scp the repo source for 'manual' "
        "entries. If the installed copy is intentionally ahead of "
        "repo, port it back into the repo FIRST — never redeploy over "
        "a newer host copy (the 2026-12-07 desktop-standard.sh "
        "power-profile regression).",
}


# repo name -> canonical name — aliased repos share one credential
# and one push:<repo> label (mirrors dispatch_repos.REPO_ALIASES)
REPO_ALIASES = {"ada-pi": "ada-voice"}


# ---------------------------------------------------------- host probe
# Runs via `ssh <host> python3 -` (or local python3 -). Stdlib only —
# runner hosts are not guaranteed to have PyYAML. Prints one JSON doc.
REMOTE_PROBE = r'''
import hashlib, json, os, re, subprocess, sys
from pathlib import Path

HOME = Path.home()
FETCH_REPO = "chaba"          # the canonical clone — the one we refresh+count
DR_ATTRS = ["close_out", "close_out_notes"]  # runner-agent finish path needs both

def run(cmd, timeout=30, cwd=None):
    try:
        r = subprocess.run(cmd, capture_output=True, text=True,
                           timeout=timeout, cwd=cwd)
        return r.returncode, (r.stdout or "").strip(), (r.stderr or "").strip()
    except Exception as e:
        return 127, "", str(e)

def sha(p):
    try:
        return hashlib.sha256(Path(p).read_bytes()).hexdigest()[:16]
    except Exception:
        return None

def repos_table():
    """host's $DISPATCH_DIR/repos.conf, else the devin-dispatch builtin."""
    conf = Path(os.environ.get("DISPATCH_DIR",
                               HOME / ".local/share/devin-dispatch")) / "repos.conf"
    table = {}
    try:
        for ln in conf.read_text().splitlines():
            ln = ln.split("#", 1)[0].strip()
            if not ln:
                continue
            p = ln.split()
            table[p[0]] = {"path": str(Path(p[1]).expanduser()),
                           "branch": p[2] if len(p) > 2 else "master"}
    except Exception:
        pass
    if not table:
        table = {"chaba": {"path": str(HOME / "CascadeProjects/chaba"),
                           "branch": "master"},
                 "ada-voice": {"path": str(HOME / "CascadeProjects/ada-voice"),
                            "branch": "main"},
                 "sunsynk-card": {"path": str(HOME /
                    "CascadeProjects/sunsynk-power-flow-card"),
                                  "branch": "main"},
                 "mddb-fork": {"path": str(HOME / "CascadeProjects/mddb-fork"),
                               "branch": "main"},
                 "gods-eye-view": {"path": str(HOME / "gods-eye-view"),
                                   "branch": "main"}}
    return table

out = {"nodename": os.uname().nodename}

rc, _, _ = run(["git", "--version"])
out["git_ok"] = rc == 0

# git identity — committer ident resolves global+repo+env, i.e. exactly
# what a dispatch checkpoint commit needs.
rc, so, se = run(["git", "var", "GIT_COMMITTER_IDENT"], cwd=str(HOME))
_, gn, _ = run(["git", "config", "--global", "user.name"])
_, ge, _ = run(["git", "config", "--global", "user.email"])
out["ident"] = {"ok": rc == 0, "detail": so or se,
                "global_name": gn, "global_email": ge}

# dispatch repo checkouts
repos = {}
for name, ent in repos_table().items():
    p = Path(ent["path"])
    e = {"path": str(p), "exists": p.is_dir(),
         "has_git": (p / ".git").exists()}
    if not e["has_git"]:
        repos[name] = e
        continue
    _, e["remote"], rse = run(["git", "-C", str(p),
                               "remote", "get-url", "origin"])
    _, e["ssh_cmd"], _ = run(["git", "-C", str(p),
                              "config", "core.sshCommand"])
    _, e["head_branch"], _ = run(["git", "-C", str(p),
                                  "rev-parse", "--abbrev-ref", "HEAD"])
    _, e["shallow"], _ = run(["git", "-C", str(p),
                              "rev-parse", "--is-shallow-repository"])
    # real push-capability probe (runner-push-cred-gap): remote URL
    # shape says nothing about credential scope — a chaba-only deploy
    # key makes another repo's git@ remote LOOK pushable (ADA-0673).
    # --dry-run exercises the auth path without touching a ref.
    if e.get("remote"):
        prc, pso, pse = run(
            ["git", "-C", str(p), "push", "--dry-run", "origin",
             "HEAD:refs/heads/__fleet-push-probe"], timeout=45)
        e["push_probe"] = prc == 0
        if prc:
            e["push_probe_err"] = (pse or pso or "")[:160]
    base = f"origin/{ent['branch']}"
    # the behind count is measured against the branch declared in
    # repos.conf, NOT the checkout's current branch — keep the measured
    # ref on the probe so the violation message can name it (a divergent
    # checkout otherwise gets a misleading "behind origin/<current>"
    # alert, as con01's mddb-fork did in 2026-11-26).
    e["base"] = base
    if name == FETCH_REPO:
        # real fetch — the count must be against today's origin, not
        # whatever the ref last saw (these checkouts never auto-pull)
        frc, _, fse = run(["git", "-C", str(p), "fetch", "-q",
                           "origin", ent["branch"]], timeout=45)
        e["fetch_ok"] = frc == 0
        if frc:
            e["fetch_err"] = (fse or "")[:200]
    brc, bso, bse = run(["git", "-C", str(p), "rev-list", "--count",
                         f"HEAD..{base}"])
    e["behind"] = int(bso) if brc == 0 and bso.isdigit() else None
    e["behind_err"] = "" if brc == 0 else (bse or "")[:160]
    repos[name] = e
out["repos"] = repos

# Content pins read from origin/master, NOT from the host's checkout: a
# stale checkout carries a stale manifest and would happily agree with a
# stale install (the 2026-11-20 Jules half-purge pattern — master had
# deleted jules.py but still shipped 107 Jules refs in runner-agent.py).
# The probe has just fetched origin above, so this is today's reference.
pins = {"ok": False, "tools": {}, "sources": {}, "checkout": {},
        "dests": {}, "err": ""}
catalog_doc = {}
try:
    prc, pso, pse = run(["git", "-C", str(HOME / "CascadeProjects/chaba"),
                         "show", "origin/master:scripts/devin/"
                                 "runner-tooling.manifest.json"])
    if prc == 0:
        catalog_doc = json.loads(pso)
        for key, val in (catalog_doc.get("tools") or {}).items():
            pins["tools"][key] = (val.get("sha256") or "")[:16]
            rel = val.get("source") or ""
            pins["sources"][key] = rel
            pins["dests"][key] = val.get("dest") or ""
            pins["checkout"][key] = sha(HOME / "CascadeProjects/chaba" / rel)
        pins["ok"] = bool(pins["tools"])
    else:
        pins["err"] = (pse or pso or "")[:160]
except Exception as ex:
    pins["err"] = (f"{type(ex).__name__}: {ex}")[:160]
out["tool_pins"] = pins

# ~/.local/bin deploy registry — repo->bin copies outside the runner
# tooling pin set (card local-bin-drift-check-beyond-runner-agent,
# OPS-2047; folded into the v2 catalog by fleet-tooling-catalog-v2,
# OPS-3151): ansible/files pools, playbook-deployed scripts, and
# repo-canonical manual installs (desktop-standard.sh et al). Expected
# content is read from origin/master — never the host's possibly-stale
# checkout — same rule as tool_pins above. Judge-side filters entries
# by the manifest's per-entry hosts list. v2 reads deploys from the
# catalog itself; the pre-v2 sibling file is the fallback during
# migration.
lb = {"ok": False, "err": "", "entries": {}}
try:
    deploys = catalog_doc.get("deploys")
    if deploys is None:
        mrc, mso, mse = run(
            ["git", "-C", str(HOME / "CascadeProjects/chaba"),
             "show", "origin/master:scripts/devin/"
                     "local-bin-deploys.manifest.json"], timeout=30)
        if mrc != 0:
            lb["err"] = (mse or mso or "")[:160]
            deploys = {}
        else:
            deploys = json.loads(mso).get("deploys") or {}
    if not lb["err"]:
        chaba_dir = HOME / "CascadeProjects/chaba"

        def blob_sha(rel):
            # sha256[:16] of a repo blob at origin/master. Bytes, not
            # text — run() strips stdout which would corrupt the hash.
            try:
                r = subprocess.run(
                    ["git", "-C", str(chaba_dir), "show",
                     "origin/master:" + rel],
                    capture_output=True, timeout=30)
            except Exception:
                return None
            if r.returncode != 0:
                return None
            return hashlib.sha256(r.stdout).hexdigest()[:16]

        for key, ent in deploys.items():
            dest = ent.get("dest") or ""
            src = ent.get("source") or ""
            dst = HOME / ".local/bin" / dest if dest else None
            lb["entries"][key] = {
                "dest": dest, "source": src,
                "hosts": ent.get("hosts") or [],
                "required": bool(ent.get("required")),
                "deploy": ent.get("deploy") or "",
                "want": blob_sha(src) if src else None,
                "exists": bool(dst is not None and dst.exists()),
                "got": sha(dst) if (dst is not None and dst.exists())
                       else None,
            }
        lb["ok"] = True
except Exception as ex:
    lb["err"] = (f"{type(ex).__name__}: {ex}")[:160]
out["local_bin"] = lb

# installed dispatch executables — deployed as single-file copies.
# Every pinned tool is hashed so the tool-pin check below covers the
# whole manifest, not just the two claim-critical tools; syntax checks
# stay limited to runner_agent/devin_dispatch (the ones whose parse
# failure actually strands claims).
inst = {}
for key, dest in (pins.get("dests") or {}).items():
    if not dest:
        continue
    path = HOME / ".local/bin" / dest
    e = {"path": str(path), "exists": path.exists(),
         "exec": os.access(path, os.X_OK), "sha": sha(path)}
    if e["exists"] and key in ("runner_agent", "devin_dispatch"):
        if key == "runner_agent":
            rc, so, se = run([sys.executable, "-c",
                              "import sys;compile(open(sys.argv[1]).read(),"
                              "sys.argv[1],'exec')", str(path)])
        else:
            rc, so, se = run(["bash", "-n", str(path)])
        e["syntax_ok"] = rc == 0
        if rc:
            e["syntax_err"] = (se or so)[:160]
    inst[key] = e
out["installed"] = inst

# $DISPATCH_DIR/repos.conf — the host's dispatch repo whitelist. Per-host
# tables are legal (kk-mac ships chaba-only), so judge() reports a
# name/branch-set diff as a note, never a violation — this is the audit
# half of card runner-tooling-drift-recurs (the sync half is
# scripts/devin/sync-runner-tools.sh via git-safe-pull).
confp = Path(os.environ.get("DISPATCH_DIR",
                            HOME / ".local/share/devin-dispatch")) / "repos.conf"
rcj = {"path": str(confp), "exists": confp.exists()}
if confp.exists():
    rcj["sha"] = sha(confp)
    ents = {}
    try:
        for ln in confp.read_text().splitlines():
            ln = ln.split("#", 1)[0].strip()
            if ln:
                p = ln.split()
                ents[p[0]] = p[2] if len(p) > 2 else "master"
    except Exception:
        pass
    rcj["entries"] = ents
out["repos_conf"] = rcj

# dispatch_repos resolution — mirror runner-agent.dr_module() exactly:
# $DISPATCH_REPOS_DIR, dir of the installed runner-agent,
# ~/CascadeProjects/chaba/scripts/board.
dr = {"resolved_dir": None, "import_ok": False, "missing": list(DR_ATTRS)}
cands = []
if os.environ.get("DISPATCH_REPOS_DIR"):
    cands.append(Path(os.environ["DISPATCH_REPOS_DIR"]))
cands.append(HOME / ".local/bin")
cands.append(HOME / "CascadeProjects/chaba/scripts/board")
for d in cands:
    f = d / "dispatch_repos.py"
    if not f.exists():
        continue
    dr["resolved_dir"] = str(d)
    dr["path"] = str(f)
    dr["sha"] = sha(f)
    sys.path.insert(0, str(d))
    try:
        import dispatch_repos as mod
        dr["import_ok"] = True
        dr["missing"] = [a for a in DR_ATTRS if not hasattr(mod, a)]
    except Exception as ex:
        dr["import_err"] = f"{type(ex).__name__}: {ex}"
    break
out["dispatch_repos"] = dr

# runner claim identity — labels/cap this host advertises (queue
# satisfiability check: a queued card whose labels no host satisfies can
# never be claimed — silent starvation, OPS-0521 class).
env = {}
try:
    unit = (HOME / ".config/systemd/user/runner-agent.service").read_text()
    for k in ("RUNNER_LABELS", "RUNNER_CAP", "RUNNER_MAX_LOAD_PC"):
        m = re.search(rf"{k}=([^\s'\"]+)", unit)
        if m:
            env[k] = m.group(1)
except Exception:
    pass
out["runner_env"] = env

# devin CLI — devin-dispatch.sh's own resolution order:
# PATH -> ~/.local/bin -> bundled desktop binary.
devin = {"path": None}
rc, so, _ = run(["sh", "-c", "command -v devin"])
cands = ([so] if rc == 0 and so else []) + [
    str(HOME / ".local/bin/devin"),
    "/usr/share/devin-desktop/resources/app/extensions/windsurf/devin/bin/devin"]
for c in cands:
    if c and Path(c).exists():
        devin["path"] = c
        break
if devin["path"]:
    rc, so, se = run([devin["path"], "--version"], timeout=20)
    devin["version"] = (so or se).splitlines()[0][:80] if rc == 0 else None
out["devin"] = devin

print(json.dumps(out))
'''


def sh(cmd: list, timeout: int = 60,
       stdin: str = "") -> subprocess.CompletedProcess:
    try:
        return subprocess.run(cmd, capture_output=True, text=True,
                              timeout=timeout, input=stdin or None)
    except Exception as e:
        return subprocess.CompletedProcess(cmd, 127, "", str(e))


def _find_key(d, key):
    """First recursive match for key — shared by fleet() and prose helpers."""
    if isinstance(d, dict):
        for k, v in d.items():
            if k == key:
                return v
            r = _find_key(v, key)
            if r is not None:
                return r
    return None


_FLEET_PROSE_CACHE: tuple = (None, "")


def fleet_prose() -> str:
    """runner_fleet prose from KANBAN_SSOT, mtime-cached; '' if unreadable."""
    global _FLEET_PROSE_CACHE
    try:
        stamp = KANBAN_SSOT.stat().st_mtime
        if _FLEET_PROSE_CACHE[0] == stamp:
            return _FLEET_PROSE_CACHE[1]
        doc = yaml.safe_load(KANBAN_SSOT.read_text()) or {}
        text = str(_find_key(doc, "runner_fleet") or "")
        _FLEET_PROSE_CACHE = (stamp, text)
        return text
    except Exception:
        return ""


def fleet() -> list[str]:
    """Dispatch hosts from ssot.kanban.yml's runner_fleet prose — the
    '<host>:' labels in that string. Env override wins; empty parse
    falls back to the hardcoded table."""
    env = os.environ.get("RUNNER_FLEET_HOSTS")
    if env:
        return [h.strip() for h in env.split(",") if h.strip()]
    try:
        text = fleet_prose()
        hosts = FLEET_HOST_RE.findall(text)
        seen = []
        for h in hosts:
            if h not in seen:
                seen.append(h)
        if seen:
            return seen
    except Exception:
        pass
    return list(FALLBACK_HOSTS)


def devin_expected(host: str) -> bool:
    """Whether this host is declared to serve the devin executor.

    con01 is script/container-only with no devin CLI by design; kk-mac
    runs launchd lanes with devin Linux-only. Flagging their missing
    devin binary as a bootstrap failure produced false runner-auto-*
    cards (OPS-1406).
    """
    text = fleet_prose()
    marks = list(FLEET_HOST_RE.finditer(text))
    for i, m in enumerate(marks):
        if m.group(1) != host:
            continue
        end = marks[i + 1].start() if i + 1 < len(marks) else len(text)
        return not bool(NO_DEVIN_RE.search(text[m.end():end]))
    return True


def probe_python(host: str) -> str:
    """Interpreter the remote probe must use on this host."""
    return PROBE_PYTHON.get(host, "python3")


def probe(host: str) -> dict | None:
    """One JSON doc from the host; None on unreachable/undecodable."""
    local = host == HOST or os.environ.get("RUNNER_FLEET_SKIP_SSH")
    cmd = ([sys.executable, "-"] if local else
           ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=8",
            host, probe_python(host), "-"])
    r = sh(cmd, timeout=SSH_TIMEOUT, stdin=REMOTE_PROBE)
    if r.returncode != 0:
        return {"_error": ((r.stderr or r.stdout).strip()[:200]
                           or f"probe rc={r.returncode}")}
    try:
        return json.loads(r.stdout)
    except Exception:
        return {"_error": f"undecodable probe output: "
                          f"{r.stdout[:160]}"}


def probe_all(hosts: list) -> list:
    """Probe every fleet host concurrently, results in `hosts` order.

    Sequential probing stacks len(hosts) x SSH_TIMEOUT — under tailnet
    congestion the ssh connect timeouts alone can exceed kanban-sync's
    10min TimeoutStartSec (the 2026-12 cap-kill pattern). The probes are
    independent read-only ssh calls, so a thread per host is safe; judge
    + card writes stay serial in main()."""
    def safe(host):
        try:
            return probe(host)
        except Exception as e:
            return {"_error": f"probe crashed: {type(e).__name__}: {e}"}
    with ThreadPoolExecutor(max_workers=max(1, len(hosts))) as ex:
        return list(ex.map(safe, hosts))


def salvage_ok(host: str, chaba_path: str) -> bool:
    """merge-sweep's actual mechanism: git fetch <host>:<path> over
    tailnet ssh from tony-dell. ls-remote probes it without writing."""
    r = sh(["git", "-c", "core.sshCommand=ssh", "ls-remote",
            f"{host}:{chaba_path}", "HEAD"], timeout=30)
    return r.returncode == 0


def push_capable(repo: dict) -> bool:
    url = repo.get("remote") or ""
    return url.startswith(("git@", "ssh://")) or \
        bool(repo.get("ssh_cmd"))


def judge(host: str, d: dict, refsha: dict) -> tuple[list, list]:
    """-> (violations, notes). Each violation is (help_key, detail)."""
    v, notes = [], []
    if d.get("_error"):
        return [("unreachable", f"probe failed: {d['_error']}")], notes
    # the host's declared capabilities — the push:<repo> label audit
    # cross-checks each repo's live push probe against this (a stale
    # label = a claim guard hole; runner-push-cred-gap)
    labels = {x.strip() for x in
              ((d.get("runner_env") or {}).get("RUNNER_LABELS") or "")
              .split(",") if x.strip()}

    git_ok = d.get("git_ok", True)
    if not git_ok:
        v.append(("git", "git --version failed — no git on host"))

    ident = d.get("ident") or {}
    if git_ok and not ident.get("ok"):
        v.append(("git-identity",
                  f"git committer ident unresolvable "
                  f"(user.name={ident.get('global_name') or 'unset'} "
                  f"user.email={ident.get('global_email') or 'unset'}) — "
                  f"dispatch checkpoint/merge commits will fail"))

    repos = d.get("repos") or {}
    chaba = repos.get("chaba") or {}
    if not git_ok:
        pass  # every repo check would be noise — the git violation says it
    elif not chaba.get("exists"):
        v.append(("clone-missing",
                  f"{chaba.get('path', '~/CascadeProjects/chaba')} does "
                  f"not exist"))
    elif not chaba.get("has_git"):
        v.append(("clone-no-git",
                  f"{chaba['path']} exists but has no .git — the mn01 "
                  f"ghost-checkout failure"))
    else:
        behind = chaba.get("behind")
        if not chaba.get("remote"):
            v.append(("remote-push", "chaba clone has no origin remote"))
        if chaba.get("fetch_ok") is False:
            if behind:
                v.append(("clone-fetch",
                          f"git fetch origin failed AND {behind} commits "
                          f"behind last-fetched ref — clone can't "
                          f"refresh ({chaba.get('fetch_err', '')[:80]})"))
            else:
                notes.append(f"chaba fetch failed but clone was current "
                             f"at last fetch — transient? "
                             f"({chaba.get('fetch_err', '')[:80]})")
        elif behind is None:
            notes.append(f"chaba behind-count unknown "
                         f"({chaba.get('behind_err') or 'shallow?'})")
        elif behind > MAX_BEHIND:
            v.append(("clone-stale",
                      f"chaba clone {behind} commits behind "
                      f"origin/master (limit {MAX_BEHIND})"))
        if chaba.get("remote") and not push_capable(chaba):
            if host != HOST and not salvage_ok(host, chaba["path"]):
                v.append(("remote-push",
                          f"origin is fetch-only "
                          f"({chaba['remote']}) and dell cannot "
                          f"ls-remote {host}:{chaba['path']} — "
                          f"merge-sweep can't salvage branches"))
            elif host != HOST:
                notes.append("chaba origin is fetch-only (by design — "
                             "no push creds); merge-sweep salvage path "
                             "verified")
            else:
                notes.append("chaba origin is fetch-only (no push "
                             "creds on this clone)")
        elif chaba.get("remote"):
            notes.append("chaba origin is push-capable")

    # push-credential audit (runner-push-cred-gap): for every repo the
    # claim guard consults, the declared push:<repo> label must agree
    # with the live `git push --dry-run` probe. A host that can push
    # nothing only strands branches — flag it.
    any_push = False
    for name, e in (repos.items() if git_ok else []):
        canon = REPO_ALIASES.get(name, name)
        adv = f"push:{canon}" in labels or f"push:{name}" in labels
        probe_ok = e.get("push_probe") is True
        if probe_ok or adv:
            any_push = True
        if name == "chaba":
            if adv and not probe_ok and e.get("remote"):
                v.append(("push-label-false",
                          f"chaba: push:chaba declared but the push "
                          f"probe fails ({e.get('push_probe_err') or '?'} "
                          f"— remove the label or fix the key)"))
            continue
        if not e.get("exists"):
            notes.append(f"no {name} checkout — host can't take "
                         f"action.repo={name} cards")
            continue
        if not e.get("has_git"):
            v.append(("repo-checkout",
                      f"{name}: {e['path']} exists but has no .git"))
            continue
        if not e.get("remote"):
            v.append(("repo-checkout",
                      f"{name}: no origin remote"))
        b = e.get("behind")
        if b is not None and b > MAX_BEHIND:
            measured = e.get("base") or f"origin/{e.get('head_branch') or '?'}"
            head = e.get("head_branch")
            divergent = (f" — checkout is on {head}, not the declared base"
                         if head and f"origin/{head}" != measured else "")
            v.append(("repo-checkout",
                      f"{name}: {b} commits behind {measured} "
                      f"(limit {MAX_BEHIND}, last-fetched basis){divergent}"))
        if e.get("remote"):
            if adv and not probe_ok:
                v.append(("push-label-false",
                          f"{name}: push:{canon} declared but the push "
                          f"probe fails ({e.get('push_probe_err') or '?'} "
                          f"— the label lies; remove it or fix the key)"))
            elif probe_ok and not adv:
                notes.append(f"{name}: push probe ok — declare "
                             f"push:{canon} in RUNNER_LABELS for the "
                             f"fast path (live probe still gates)")
            else:
                notes.append(f"{name}: push probe fails "
                             f"({(e.get('push_probe_err') or '?')[:60]}) "
                             f"— {canon} dispatches defer to a pushable "
                             f"host; stranded work relays via board-api")
    if git_ok and (d.get("installed") or {}).get("runner_agent",
                                                {}).get("exists") \
            and not any_push:
        v.append(("no-push-creds",
                  "runner-agent installed but no repo push-capable "
                  "(no push:<repo> label, every probe fails) — this "
                  "host can only strand dispatch branches"))

    inst = d.get("installed") or {}

    # Content pins from origin/master catch stale checkouts that agree
    # with stale installs, and stale installs whose local checkout was
    # itself behind. The sha comparison below only covers installed vs
    # THIS host's checkout, which is blind to both.
    pins = d.get("tool_pins") or {}
    if not pins.get("ok"):
        notes.append("tool pins unreadable from origin/master "
                     f"({pins.get('err') or 'manifest missing'})")
    else:
        for key, want in (pins.get("tools") or {}).items():
            label = key.replace("_", "-")
            got_checkout = (pins.get("checkout") or {}).get(key)
            if got_checkout and got_checkout != want:
                v.append(("tool-pin",
                          f"{label}: checkout sha {got_checkout} != pin "
                          f"{want} — chaba clone is stale/divergent"))
            got_inst = (inst.get(key) or {}).get("sha")
            if got_inst and got_inst != want:
                v.append(("tool-pin",
                          f"~/.local/bin/{label} sha {got_inst} != pin "
                          f"{want} — installed build is stale"))

    # ~/.local/bin deploy registry (local-bin-drift-check-beyond-
    # runner-agent): every manifest entry whose declared hosts include
    # this host. want = sha256 of the repo blob at origin/master,
    # computed probe-side; got = installed file sha. An entry absent
    # from the registry is by definition host-local and unjudged.
    lb = d.get("local_bin") or {}
    if not lb.get("ok"):
        notes.append("local-bin deploy manifest unreadable from "
                     f"origin/master ({lb.get('err') or 'missing'})")
    else:
        for key, e in (lb.get("entries") or {}).items():
            if host not in (e.get("hosts") or []):
                continue
            label = e.get("dest") or key
            src = e.get("source") or "?"
            if not e.get("want"):
                notes.append(f"~/.local/bin/{label}: source {src} "
                             f"unreadable at origin/master — drift "
                             f"unjudged")
                continue
            if not e.get("exists"):
                if e.get("required"):
                    v.append(("local-bin",
                              f"~/.local/bin/{label} missing — declared "
                              f"repo deploy ({src}; {e.get('deploy') or '?'})"))
                continue
            if e.get("got") and e["got"] != e["want"]:
                dep = e.get("deploy") or "its deploy path"
                v.append(("local-bin",
                          f"~/.local/bin/{label} sha {e['got']} != repo "
                          f"{e['want']} ({src}) — installed copy drifted; "
                          f"redeploy via {dep}. If the host copy is "
                          f"intentionally ahead, port it into the repo "
                          f"FIRST"))

    for key, label in (("runner_agent", "runner-agent"),
                       ("devin_dispatch", "devin-dispatch")):
        if key == "devin_dispatch" and not devin_expected(host):
            notes.append("devin-dispatch intentionally absent — declared "
                         "lanes do not serve the devin executor")
            continue
        e = inst.get(key) or {}
        if not e.get("exists"):
            v.append((label, f"~/.local/bin/{label} missing — host "
                             f"can't {'claim cards' if key == 'runner_agent' else 'start dispatch sessions'}"))
            continue
        if not e.get("exec"):
            v.append((label, f"~/.local/bin/{label} not executable"))
        if e.get("syntax_ok") is False:
            v.append((label, f"~/.local/bin/{label} fails syntax check: "
                             f"{e.get('syntax_err', '')}"))
        elif refsha.get(key) and e.get("sha") and \
                e["sha"] != refsha[key]:
            v.append((label, f"~/.local/bin/{label} sha {e['sha']} != "
                             f"repo {refsha[key]} — installed copy "
                             f"drifted; redeploy"))

    dr = d.get("dispatch_repos") or {}
    if not dr.get("resolved_dir"):
        v.append(("dispatch-repos",
                  "no dispatch_repos.py resolvable — runner-agent "
                  "close-out would crash (dr_module() finds nothing)"))
    elif not dr.get("import_ok"):
        v.append(("dispatch-repos",
                  f"dispatch_repos import fails: "
                  f"{dr.get('import_err', '?')}"))
    elif dr.get("missing"):
        v.append(("dispatch-repos",
                  f"dispatch_repos at {dr['path']} lacks "
                  f"{', '.join(dr['missing'])} — the idc01 "
                  f"crash-loop"))
    elif refsha.get("dispatch_repos") and dr.get("sha") and \
            dr["sha"] != refsha["dispatch_repos"]:
        notes.append(f"dispatch_repos copy differs from repo "
                     f"(sha {dr['sha']} vs {refsha['dispatch_repos']}) "
                     f"— functional attrs present")

    # repos.conf audit (card runner-tooling-drift-recurs): the whitelist
    # is per-host by design — kk-mac ships chaba-only — so differences
    # are notes for review, never violations. Missing entirely while
    # devin-dispatch is installed means the builtin table applies.
    rcj = d.get("repos_conf") or {}
    if (inst.get("devin_dispatch") or {}).get("exists"):
        if not rcj.get("exists"):
            notes.append("repos.conf missing — devin-dispatch builtin "
                         "repo table in use")
        elif "entries" in rcj:
            canon = conf_entries(CANON_REPOS_CONF)
            host_e = rcj["entries"]
            extra = sorted(set(host_e) - set(canon))
            missing = sorted(set(canon) - set(host_e))
            bdiff = sorted(n for n in set(host_e) & set(canon)
                           if host_e[n] != canon[n])
            if extra or missing or bdiff:
                notes.append(f"repos.conf differs from canonical "
                             f"(extra={extra} missing={missing} "
                             f"branch-diff={bdiff}) — per-host table, "
                             f"review only")

    devin = d.get("devin") or {}
    if not devin_expected(host):
        notes.append("devin CLI intentionally absent — declared lanes "
                     "do not serve the devin executor")
    elif not devin.get("path"):
        v.append(("devin-cli", "no devin binary resolvable (PATH, "
                               "~/.local/bin, bundled) — dispatch cards "
                               "can't start"))
    elif devin["path"].startswith("/usr/share/devin-desktop"):
        notes.append(f"devin resolves only to the bundled desktop copy "
                     f"({devin.get('version') or 'version unknown'}) — "
                     f"devin-dispatch.sh warns this may be stale")
    else:
        notes.append(f"devin: {devin['path']}"
                     + (f" ({devin['version']})"
                        if devin.get("version") else ""))
    return v, notes


# ------------------------------------------------------------ cards
def card_path(host: str) -> Path:
    safe = "".join(c if c.isalnum() or c in "-_" else "-" for c in host)
    return CARDS / f"runner-auto-{safe}.yml"


def load_card(path: Path) -> dict:
    try:
        return yaml.safe_load(path.read_text()) or {}
    except Exception:
        return {}


def upsert_card(path: Path, host: str, violations: list,
                notes: list, now: float, today: str) -> str:
    card = load_card(path)
    opened = card.get("updated") if card.get("column") == "review" \
        else today
    try:
        age_h = (now - time.mktime(
            time.strptime(str(opened), "%Y-%m-%d"))) / 3600
    except (ValueError, TypeError):
        age_h = 0
    fails = "; ".join(detail for _, detail in violations)
    help_lines = [f"- {k}: {HELP[k]}" for k, _ in violations]
    note = f"Failing: {fails}."
    if notes:
        note += " Info: " + "; ".join(notes) + "."
    card.update({
        "id": f"runner-auto-{host}",
        "title": f"Runner host `{host}` fails {len(violations)} "
                 f"dispatch bootstrap check(s)",
        "brief": (f"Automated fleet audit found provisioning gaps on "
                  f"{host} that will strand dispatch cards. Read the "
                  f"note, fix on the host, close the card."),
        "column": "review",
        "review_kind": "triage",
        "generated": "runner-fleet-health",
        "program": "chaba-ci",
        "area": "dispatch",
        "priority": "high" if age_h >= ESCALATE_H else "medium",
        "note": note[:900],
        "help": "Per-check fixes:\n" + "\n".join(help_lines),
        "updated": opened,
    })
    if path.exists() and card == load_card(path):
        return "unchanged"
    card_io.atomic_dump_card(path, card)
    return "updated"


def close_card(path: Path, host: str, today: str, why: str) -> bool:
    card = load_card(path)
    if card.get("column") != "review" or \
            card.get("generated") != "runner-fleet-health":
        return False
    card["column"] = "done"
    card["note"] = f"Auto-recovered {today}: {why}."
    card["updated"] = today
    card_io.atomic_dump_card(path, card)
    return True


def queue_satisfiability(probes: dict) -> int:
    """Flag queued cards whose labels/host-pin no live runner can satisfy —
    otherwise they sit in 'queued' forever, invisible (OPS-0521 class).
    One fleet-level card, runner-auto-queue, mirrors the host lifecycle."""
    path = CARDS / "runner-auto-queue.yml"
    today = time.strftime("%Y-%m-%d")
    # label sets per probed-ok host — plus each repo the live push probe
    # proved, as push:<repo> (runner-push-cred-gap: labels AND probed
    # credentials both count, matching the claim guard's logic)
    can = {}
    for host, d in probes.items():
        if not isinstance(d, dict) or d.get("_error"):
            continue
        labels = {x.strip() for x in
                  ((d.get("runner_env") or {}).get("RUNNER_LABELS") or "")
                  .split(",") if x.strip()}
        for rname, e in (d.get("repos") or {}).items():
            if isinstance(e, dict) and e.get("push_probe"):
                labels.add(f"push:{REPO_ALIASES.get(rname, rname)}")
        can[host] = labels
    stranded = []
    for p in sorted(CARDS.glob("*.yml")):
        try:
            card = yaml.safe_load(p.read_text()) or {}
        except Exception:
            continue
        a = _act(card)
        if a.get("status") != "queued" or (a.get("type") or "dispatch") \
                not in ("dispatch", "container", "script", "devin"):
            continue
        needs = set(a.get("labels") or [])
        if (a.get("type") or "dispatch") == "dispatch":
            # implicit requirement: some host must be able to PUSH the
            # card's repo — the claim guard's real test (probe result),
            # not just a declared label
            repo = REPO_ALIASES.get(str(a.get("repo") or "chaba"),
                                    str(a.get("repo") or "chaba"))
            needs = needs | {f"push:{repo}"}
        pin = a.get("host")
        if pin:
            ok = pin in can and needs <= can.get(pin, set())
            why = f"pinned to {pin} " + (
                "not in live fleet" if pin not in can
                else f"lacks labels {sorted(needs - can[pin])}")
        else:
            ok = any(needs <= labels for labels in can.values())
            why = (f"labels {sorted(needs)} satisfied by no live runner "
                   f"(fleet advertises {sorted(set().union(*can.values()) or set())})")
        if not ok:
            stranded.append(f"{card.get('id', p.stem)}: {why}")
    card = load_card(path)
    if stranded:
        card.update({
            "id": "runner-auto-queue",
            "title": f"{len(stranded)} queued card(s) unsatisfiable by "
                     "the live runner fleet",
            "brief": ("action.labels/action.host are hard requirements — "
                      "a queued card nothing satisfies starves silently. "
                      "Fix the card's requirements or teach a host the "
                      "label (RUNNER_LABELS in runner-agent.service + "
                      "mirror in ssot.kanban.yml runner_fleet)."),
            "column": "review",
            "review_kind": "triage",
            "generated": "runner-fleet-health",
            "program": "chaba-ci",
            "area": "dispatch",
            "priority": "high",
            "note": "\n".join(f"- {s}" for s in stranded)[:1400],
            "updated": today,
        })
        if card != load_card(path):
            card_io.atomic_dump_card(path, card)
            return len(stranded)
        return len(stranded)
    if path.exists() and card.get("column") == "review":
        card["column"] = "done"
        card["note"] = f"Auto-recovered {today}: every queued card is claimable."
        card["updated"] = today
        card_io.atomic_dump_card(path, card)
    return 0


def main() -> int:
    now = time.time()
    today = time.strftime("%Y-%m-%d")
    refsha = {k: hashlib.sha256(p.read_bytes()).hexdigest()[:16]
              if p.exists() else None for k, p in REFS.items()}
    hosts = fleet()
    n_bad = n_ok = n_close = 0
    probes = probe_all(hosts)
    for host, d in zip(hosts, probes):
        try:
            violations, notes = judge(host, d or {"_error": "no probe"},
                                      refsha)
        except Exception as e:
            violations, notes = [("unreachable",
                                  f"judge crashed: {type(e).__name__}: "
                                  f"{e}")], []
        path = card_path(host)
        if violations:
            n_bad += 1
            rc = upsert_card(path, host, violations, notes, now, today)
            for k, detail in violations:
                print(f"FAIL {host}/{k}: {detail}", file=sys.stderr)
        else:
            n_ok += 1
            if path.exists() and close_card(
                    path, host, today, "all bootstrap checks pass"):
                n_close += 1
    # retired fleet hosts never get probed — close their stale cards.
    for path in CARDS.glob("runner-auto-*.yml"):
        host = path.stem.removeprefix("runner-auto-")
        if host != "queue" and host not in hosts and close_card(
                path, host, today, "host left the dispatch fleet"):
            n_close += 1
    n_starved = queue_satisfiability(dict(zip(hosts, probes)))
    print(f"runner-fleet-health: {n_bad} hosts failing, {n_ok} ok, "
          f"{n_close} cards auto-closed, {n_starved} queued cards "
          f"unsatisfiable ({len(hosts)} hosts)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
