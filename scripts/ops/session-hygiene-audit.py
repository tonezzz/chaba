#!/usr/bin/env python3
"""session-hygiene-audit.py — detect session litter that survives because
a session never ran finish-and-close (OPS-3935, extended 2027-01-02 for
card session-close-hygiene-audit-job).

Runs per-host (ssot.jobs.yml session-hygiene-audit on the session-capable
fleet: tony_dell, idc03, tony_omen, mn01, macbook, idc02). Local checks
only, all read-only. Emits focus-inbox signals via board-api /inbox ONLY
on anomalies — silence when clean (noise policy).

Checks:
  1. git stashes older than STASH_AGE_DAYS in session-capable checkouts
  2. *.local-conflict-* artifacts under ~/CascadeProjects (git-safe-pull
     leftovers; resolved content is already tracked)
  3. worktree count above WT_COUNT_MAX (GC should hold it near ~15)
  4. exec checkout > BEHIND_MAX commits behind origin/master (stale
     remote-tracking refs / broken repo-sync)
  5. untracked non-job files in exec-role checkouts (role file
     <gitdir>/chaba-role == exec): docs/ssot strays and .local-*/.bak-*
     collision litter always flag; total untracked > UNTRACKED_MAX flags
  6. worktree-gc coverage gaps: session working dirs resolving to repos
     git-worktree-gc.sh cannot discover (main checkout outside
     ~/CascadeProjects, not in WT_GC_REPOS static list, no dispatch-wt-*
     under ~/CascadeProjects); clean worktrees older than GC retention
     that survived the 4h GC (repo not covered or GC unhealthy); gauge:
     resumable sessions (idle 24h-30d) whose cwd is a linked worktree —
     WT_GC_LIVE_HOURS=24 means the live-session guard no longer protects
     them (GAUGE_REPEAT_DAYS cadence, not per-session spam)
  7. canonical-doc drift spot-check: verified-stamp docs under docs/kb +
     docs/bench whose repo-relative path refs are broken or were last
     committed AFTER the doc (doc predates merged infra changes)
  8. remote-side leftovers: sshd @notty sessions, tmux/screen sessions,
     transient devin-task-*/runner-*/run-r* units, outbound ssh
     -N/-L/-R/-D tunnels — all older than their *_HOURS thresholds

Dedupe: /inbox never dedupes, so findings carry a signature in
~/.local/state/session-hygiene-audit.json — anomaly findings re-emit only
when the signature changes or REPEAT_DAYS elapsed; gauge findings emit at
most once per GAUGE_REPEAT_DAYS. DRY_RUN=1 prints, writes no state, emits
nothing.

Env: BOARD_API (default idc03 tailnet), AUDIT_HOST label,
     STASH_AGE_DAYS=14, WT_COUNT_MAX=20, BEHIND_MAX=50,
     UNTRACKED_MAX=25, GC_RETAIN_DAYS=7, SESSION_LOOKBACK_DAYS=30,
     DOC_SCAN_MAX=40, DOC_MAX_REFS=30,
     SSHD_LEFTOVER_HOURS=48, TMUX_LEFTOVER_HOURS=72,
     SCREEN_LEFTOVER_HOURS=48, TRANSIENT_UNIT_HOURS=24,
     SSH_TUNNEL_HOURS=24, REPEAT_DAYS=7, GAUGE_REPEAT_DAYS=7,
     DRY_RUN=1.
"""
import hashlib
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import time
import urllib.request
from datetime import datetime, timezone, timedelta
from pathlib import Path

HOME = Path.home()
PC = HOME / "CascadeProjects"
REPO = Path(__file__).resolve().parents[2]
API = os.environ.get(
    "BOARD_API",
    os.environ.get("RUNNER_API",
                   "https://idc03.taila0626a.ts.net:10000")).rstrip("/")
HOST = os.environ.get("AUDIT_HOST") or os.uname().nodename
STATE = Path(os.environ.get(
    "HYGIENE_AUDIT_STATE",
    HOME / ".local/state/session-hygiene-audit.json"))
STASH_AGE_DAYS = int(os.environ.get("STASH_AGE_DAYS", "14"))
WT_COUNT_MAX = int(os.environ.get("WT_COUNT_MAX", "20"))
BEHIND_MAX = int(os.environ.get("BEHIND_MAX", "50"))
UNTRACKED_MAX = int(os.environ.get("UNTRACKED_MAX", "25"))
GC_RETAIN_DAYS = int(os.environ.get("GC_RETAIN_DAYS", "7"))
SESSION_LOOKBACK_DAYS = int(os.environ.get("SESSION_LOOKBACK_DAYS", "30"))
DOC_SCAN_MAX = int(os.environ.get("DOC_SCAN_MAX", "40"))
DOC_MAX_REFS = int(os.environ.get("DOC_MAX_REFS", "30"))
SSHD_LEFTOVER_HOURS = int(os.environ.get("SSHD_LEFTOVER_HOURS", "48"))
TMUX_LEFTOVER_HOURS = int(os.environ.get("TMUX_LEFTOVER_HOURS", "72"))
SCREEN_LEFTOVER_HOURS = int(os.environ.get("SCREEN_LEFTOVER_HOURS", "48"))
TRANSIENT_UNIT_HOURS = int(os.environ.get("TRANSIENT_UNIT_HOURS", "24"))
SSH_TUNNEL_HOURS = int(os.environ.get("SSH_TUNNEL_HOURS", "24"))
REPEAT_DAYS = float(os.environ.get("REPEAT_DAYS", "7"))
GAUGE_REPEAT_DAYS = float(os.environ.get("GAUGE_REPEAT_DAYS", "7"))
DRY = os.environ.get("DRY_RUN") == "1"
ICT = timezone(timedelta(hours=7))
NOW = time.time()

# git-worktree-gc.sh WT_GC_REPOS static list (kept in sync by comment —
# the script auto-discovers dispatch-wt-* owners, mirrored here for the
# coverage check).
GC_STATIC_REPOS = {
    str(PC / "chaba"),
    str(PC / "ada-voice"),
    str(PC / "sunsynk-power-flow-card"),
    str(PC / "mddb-fork"),
    str(HOME / "gods-eye-view"),
}

SESS_DB = HOME / ".local/share/devin/cli/sessions.db"


def _git(repo: Path, *args: str, timeout: int = 20) -> str:
    try:
        return subprocess.run(
            ["git", "-C", str(repo), *args],
            capture_output=True, text=True, timeout=timeout).stdout
    except Exception:
        return ""


def _sh(args: list[str], timeout: int = 30) -> str:
    try:
        return subprocess.run(
            args, capture_output=True, text=True, timeout=timeout).stdout
    except Exception:
        return ""


def _checkout_repos() -> list[Path]:
    """Distinct main checkouts under ~/CascadeProjects (dedupe worktrees
    by git-common-dir so a repo with 20 worktrees counts once)."""
    seen, out = set(), []
    for d in sorted(PC.iterdir()) if PC.is_dir() else []:
        if not (d / ".git").exists():
            continue
        common = _git(d, "rev-parse", "--path-format=absolute",
                      "--git-common-dir").strip()
        # <main>/.git for both normal repos and linked worktrees — the
        # parent is always the main checkout root.
        main = (Path(common).parent if Path(common).name == ".git"
                else d)
        key = str(main)
        if key not in seen:
            seen.add(key)
            out.append(d)
    return out


def _gitdir(repo: Path) -> str:
    return _git(repo, "rev-parse", "--absolute-git-dir").strip()


def _role(repo: Path) -> str:
    gd = _gitdir(repo)
    if not gd:
        return ""
    try:
        return (Path(gd) / "chaba-role").read_text().strip()
    except Exception:
        return ""


def _main_root(repo: Path) -> Path:
    common = _git(repo, "rev-parse", "--path-format=absolute",
                  "--git-common-dir").strip()
    return Path(common).parent if Path(common).name == ".git" else repo


def _is_linked_worktree(repo: Path) -> bool:
    gd = _gitdir(repo)
    cd = _git(repo, "rev-parse", "--path-format=absolute",
              "--git-common-dir").strip()
    return bool(gd and cd and gd != cd)


# --- session.db helpers -------------------------------------------------

def _session_dirs() -> list[tuple[str, float]]:
    """(path, last_activity_at) for session working dirs + workspace_dirs
    within SESSION_LOOKBACK_DAYS. Empty list when the DB is absent."""
    if not SESS_DB.exists():
        return []
    cutoff = NOW - SESSION_LOOKBACK_DAYS * 86400
    out = []
    try:
        con = sqlite3.connect(f"file:{SESS_DB}?mode=ro", uri=True,
                              timeout=5)
        rows = con.execute(
            "SELECT working_directory, workspace_dirs, last_activity_at"
            " FROM sessions WHERE last_activity_at > ?",
            (cutoff,)).fetchall()
        con.close()
    except Exception:
        return []
    for wd, ws, ts in rows:
        dirs = [wd] if wd else []
        try:
            dirs += [d for d in json.loads(ws or "[]") if d]
        except Exception:
            pass
        for d in dirs:
            out.append((d, float(ts or 0)))
    return out


# --- checks ---------------------------------------------------------------

def check_stashes() -> list[str]:
    """Stashes older than STASH_AGE_DAYS in any session checkout."""
    findings = []
    cutoff = datetime.now(ICT).timestamp() - STASH_AGE_DAYS * 86400
    for repo in _checkout_repos():
        lines = [l for l in _git(repo, "stash", "list").splitlines() if l]
        if not lines:
            continue
        # stash list has no dates; use `git log -g --format=%ct refs/stash`
        ts = _git(repo, "log", "-g", "--format=%ct", "refs/stash",
                  timeout=15).split()
        oldest = min((int(t) for t in ts if t.isdigit()), default=0)
        if oldest and oldest < cutoff:
            findings.append(
                f"{repo.name}: {len(lines)} stash(es), oldest "
                f"{datetime.fromtimestamp(oldest, ICT):%Y-%m-%d} "
                f">{STASH_AGE_DAYS}d")
    return findings


def check_conflict_files() -> list[str]:
    findings = []
    try:
        r = subprocess.run(
            ["find", str(PC), "-name", "node_modules", "-prune", "-o",
             "-name", "*.local-conflict-*", "-print"],
            capture_output=True, text=True, timeout=60)
        hits = [l for l in r.stdout.splitlines() if l.strip()]
        if hits:
            findings.append(
                f"{len(hits)} .local-conflict-* artifact(s) under "
                f"~/CascadeProjects (e.g. {Path(hits[0]).name})")
    except Exception:
        pass
    return findings


def check_worktrees() -> list[str]:
    findings = []
    for repo in _checkout_repos():
        n = len([l for l in _git(repo, "worktree", "list").splitlines()
                 if l.strip()])
        if n > WT_COUNT_MAX:
            findings.append(f"{repo.name}: {n} worktrees > {WT_COUNT_MAX}")
    return findings


def check_behind() -> list[str]:
    findings = []
    for repo in _checkout_repos():
        _git(repo, "fetch", "origin", "master", timeout=30)
        out = _git(repo, "rev-list", "--count", "HEAD..origin/master",
                   timeout=20).strip()
        try:
            behind = int(out)
        except ValueError:
            continue
        if behind > BEHIND_MAX:
            findings.append(f"{repo.name}: {behind} commits behind "
                            f"origin/master > {BEHIND_MAX}")
    return findings


def check_untracked_exec() -> list[tuple[str, str]]:
    """Untracked non-job files in exec-role checkouts. Returns
    (finding_text, signature_material) pairs — the signature uses the
    untracked path set so count churn alone doesn't re-alert."""
    findings = []
    seen_tops = set()
    for d in sorted(PC.iterdir()) if PC.is_dir() else []:
        if not (d / ".git").exists():
            continue
        if _role(d) != "exec":
            continue
        top = _git(d, "rev-parse", "--show-toplevel").strip() or str(d)
        if top in seen_tops:
            continue
        seen_tops.add(top)
        out = _git(d, "status", "--porcelain", timeout=60)
        untracked = sorted(
            l[3:] for l in out.splitlines() if l.startswith("?? "))
        if not untracked:
            continue
        ssot_stray = [p for p in untracked
                      if p.startswith("docs/ssot/")
                      and not p.startswith("docs/ssot/focus-inbox/")]
        junk = [p for p in untracked
                if ".local-" in p or ".bak-" in p]
        if not (ssot_stray or junk or len(untracked) > UNTRACKED_MAX):
            continue
        name = Path(top).name
        parts = [f"{name}: {len(untracked)} untracked file(s) in exec "
                 f"checkout (>{UNTRACKED_MAX} or ssot/collision litter)"]
        if ssot_stray:
            parts.append(f"{len(ssot_stray)} under docs/ssot/ "
                         f"(e.g. {ssot_stray[0]})")
        if junk:
            parts.append(f"{len(junk)} .local-*/.bak-* collision litter")
        sig = "|".join(untracked[:200])
        findings.append(("; ".join(parts), sig))
    return findings


def _worktree_paths(repo: Path) -> list[str]:
    out = _git(repo, "worktree", "list", "--porcelain", timeout=20)
    return [l.split(" ", 1)[1] for l in out.splitlines()
            if l.startswith("worktree ")]


def _wt_age_days(wt: str) -> float:
    """Same age model as git-worktree-gc.sh: max(last commit ts, dir mtime).
    Dir mtime is checked first — a fresh mtime proves young without a git
    call."""
    try:
        d_ts = int(os.stat(wt).st_mtime)
    except Exception:
        return 0.0
    if NOW - d_ts <= GC_RETAIN_DAYS * 86400:
        return (NOW - d_ts) / 86400
    c_ts = 0
    try:
        c_ts = int(_git(Path(wt), "log", "-1", "--format=%ct",
                        timeout=10).strip() or 0)
    except Exception:
        pass
    return (NOW - max(c_ts, d_ts)) / 86400


def _gc_covered(main: Path, wts: list[str]) -> bool:
    """Mirror of git-worktree-gc.sh discovery: static WT_GC_REPOS list or
    a worktree under ~/CascadeProjects/dispatch-wt-*."""
    if str(main) in GC_STATIC_REPOS:
        return True
    prefix = str(PC / "dispatch-wt-")
    return any(w.startswith(prefix) for w in wts)


def check_gc_coverage() -> tuple[list[str], list[str]]:
    """worktree-gc coverage holes. Returns (anomaly findings, gauge
    findings)."""
    anomalies, gauges = [], []
    wts_cache: dict[str, list[str]] = {}

    def _wts(main: Path) -> list[str]:
        key = str(main)
        if key not in wts_cache:
            wts_cache[key] = _worktree_paths(main)
        return wts_cache[key]

    # --- repos owning session dirs that GC cannot discover -------------
    uncovered = {}   # main_root -> example session dir
    session_wts = {}  # linked-worktree path -> newest session ts
    for d, ts in _session_dirs():
        p = Path(d)
        if not p.is_dir():
            continue
        top = _git(p, "rev-parse", "--show-toplevel").strip()
        if not top:
            continue
        main = _main_root(Path(top))
        if not _gc_covered(main, _wts(main)):
            uncovered.setdefault(str(main), d)
        # gauge: session cwd is a linked worktree, idle >24h
        if ts < NOW - 86400 and _is_linked_worktree(p):
            session_wts[d] = max(session_wts.get(d, 0), ts)
    for main, example in sorted(uncovered.items()):
        anomalies.append(
            f"session repo {main} invisible to git-worktree-gc "
            f"(outside ~/CascadeProjects, not in WT_GC_REPOS, no "
            f"dispatch-wt-* owner; e.g. session cwd {example})")
    if session_wts:
        newest = max(session_wts.values())
        gauges.append(
            f"{len(session_wts)} session cwd(s) are linked worktrees idle "
            f">24h — WT_GC_LIVE_HOURS guard expired, GC may reap under "
            f"resumable sessions (newest idle "
            f"{(NOW - newest) / 3600:.0f}h; e.g. "
            f"{sorted(session_wts)[0]})")
    # --- clean worktrees older than retention that survived GC ---------
    stale = []
    for repo in _checkout_repos():
        main = _main_root(repo)
        for wt in _wts(main):
            if wt == str(main):
                continue
            if not Path(wt).is_dir():
                continue
            if _wt_age_days(wt) <= GC_RETAIN_DAYS:
                continue
            dirty = _git(Path(wt), "status", "--porcelain",
                         timeout=20).strip()
            if not dirty:
                stale.append(wt)
    for wt in stale[:10]:
        anomalies.append(
            f"clean worktree {wt} older than {GC_RETAIN_DAYS}d survived "
            f"git-worktree-gc — repo likely outside GC discovery")
    if len(stale) > 10:
        anomalies.append(f"... and {len(stale) - 10} more stale clean "
                         f"worktrees")
    return anomalies, gauges


# --- canonical-doc drift spot-check --------------------------------------

VERIFY_RE = re.compile(
    r"(?:verified|Verified|last verified|verified against)[^\n]{0,80}?"
    r"(20\d{2}-\d{2}-\d{2})")
PATH_RE = re.compile(
    r"`((?:scripts|docs|systemd|ansible|experiments|tests|evals|infra)/"
    r"[A-Za-z0-9_./-]+\.(?:py|sh|yml|yaml|md|service|timer|json|toml|"
    r"cfg|ini|mjs|ts|js))`")
DOC_ROOTS = ("docs/kb", "docs/bench")
DOC_LOOKBACK_DAYS = int(os.environ.get("DOC_LOOKBACK_DAYS", "21"))


def _base_ref() -> str:
    for ref in ("origin/HEAD", "origin/master", "origin/main",
                "master", "main", "HEAD"):
        if _git(REPO, "rev-parse", "--verify", "-q", ref).strip():
            return ref
    return "HEAD"


def _repo_change_ts(base: str) -> dict[str, int]:
    """path -> newest commit ts within DOC_LOOKBACK_DAYS, from ONE
    `git log --name-only` pass. Unfiltered on purpose: pathspec
    restricting to ~300 watched paths made the walk SLOWER (per-commit
    pathspec matching), and per-path `git log -1` was the original
    bottleneck — one windowed walk is the cheapest shape here."""
    cutoff = int(NOW - DOC_LOOKBACK_DAYS * 86400)
    try:
        r = subprocess.run(
            ["git", "-C", str(REPO), "log", f"--since=@{cutoff}",
             "--format=@%ct", "--name-only", base],
            capture_output=True, text=True, timeout=120)
        out = r.stdout
    except Exception:
        out = ""
    ts_map: dict[str, int] = {}
    cur = 0
    for line in out.splitlines():
        if line.startswith("@") and line[1:].isdigit():
            cur = int(line[1:])
        elif line.strip() and cur:
            p = line.strip()
            if p not in ts_map:
                ts_map[p] = cur
    return ts_map


def _stamp_ts(stamp: str) -> int:
    try:
        return int(datetime.strptime(stamp, "%Y-%m-%d")
                   .replace(tzinfo=ICT).timestamp())
    except Exception:
        return 0


def _doc_refs(text: str) -> list[str]:
    refs = []
    for m in PATH_RE.finditer(text):
        r = m.group(1).rstrip(".,;:)\"'")
        if "*" in r or "<" in r or ">" in r:
            continue
        if r not in refs:
            refs.append(r)
        if len(refs) >= DOC_MAX_REFS:
            break
    return refs


def check_doc_drift() -> list[str]:
    """Spot-check verified canonical docs: broken repo-path refs, or
    refs last-committed >24h after the doc's verified stamp (doc
    predates merged infra changes — the consolidation-doc drift class).
    The stamp date is the freshness baseline — zero per-doc git calls."""
    findings = []
    if not REPO.is_dir():
        return findings
    cands = []
    for root in DOC_ROOTS:
        base = REPO / root
        if not base.is_dir():
            continue
        for p in sorted(base.rglob("*")):
            if p.suffix not in (".md", ".yml", ".yaml"):
                continue
            rel = p.relative_to(REPO).as_posix()
            # retired/archive docs aren't canonical refs — they'd flag
            # forever on any infra churn near their old path refs
            if "/retired" in rel or "/archive/" in rel \
                    or rel.startswith("docs/kb/archive"):
                continue
            try:
                head = p.read_text(errors="replace")[:8000]
            except Exception:
                continue
            m = VERIFY_RE.search(head)
            if m:
                cands.append((m.group(1), p))
    cands.sort(key=lambda c: c[0], reverse=True)
    docs = cands[:DOC_SCAN_MAX]
    if not docs:
        return findings
    per_doc = []
    for stamp, doc in docs:
        try:
            text = doc.read_text(errors="replace")
        except Exception:
            continue
        rel = doc.relative_to(REPO).as_posix()
        refs = _doc_refs(text)
        if refs:
            per_doc.append((stamp, rel, refs))
    if not per_doc:
        return findings
    base = _base_ref()
    ts_map = _repo_change_ts(base)
    for stamp, rel, refs in per_doc:
        stamp_ts = _stamp_ts(stamp)
        doc_ts = max(ts_map.get(rel, 0), stamp_ts)
        broken, newest, newest_ref = [], 0, ""
        for r in refs:
            if not (REPO / r).exists():
                broken.append(r)
                continue
            ts = ts_map.get(r, 0)
            if ts > newest:
                newest, newest_ref = ts, r
        if broken:
            findings.append(
                f"{rel}: {len(broken)} broken path ref(s) "
                f"(e.g. {broken[0]}) — verified {stamp}")
        if newest and doc_ts and newest > doc_ts + 86400:
            findings.append(
                f"{rel}: predates {newest_ref} "
                f"(committed {datetime.fromtimestamp(newest, ICT):%Y-%m-%d}"
                f" vs verified {stamp}) — may need re-verify")
    return findings


# --- remote-side leftovers -----------------------------------------------

def _ps() -> list[tuple[int, str]]:
    """(etimes_seconds, args) for every process."""
    out = _sh(["ps", "-eo", "etimes=,args="], timeout=20)
    rows = []
    for line in out.splitlines():
        line = line.strip()
        if not line:
            continue
        parts = line.split(None, 1)
        if len(parts) == 2 and parts[0].isdigit():
            rows.append((int(parts[0]), parts[1]))
    return rows


def check_remote_leftovers() -> list[str]:
    findings = []
    procs = _ps()
    # sshd @notty sessions — abandoned SSH logins/tunnels (interactive
    # @pts sessions are humans at keyboards, not litter)
    notty = [(e, a) for e, a in procs
             if "sshd:" in a and "@notty" in a
             and e > SSHD_LEFTOVER_HOURS * 3600]
    if notty:
        users = sorted({a.split("@", 1)[0].split(":")[-1].strip()
                        for _, a in notty})
        oldest = max(e for e, _ in notty) / 3600
        findings.append(
            f"{len(notty)} sshd @notty session(s) >{SSHD_LEFTOVER_HOURS}h "
            f"(users: {', '.join(users[:6])}; oldest {oldest:.0f}h) — "
            f"abandoned ssh/tunnel?")
    # tmux sessions
    if shutil.which("tmux"):
        out = _sh(["tmux", "list-sessions", "-F",
                   "#{session_name} #{session_created}"], timeout=10)
        old = []
        for line in out.splitlines():
            parts = line.split()
            if len(parts) == 2 and parts[1].isdigit():
                age_h = (NOW - int(parts[1])) / 3600
                if age_h > TMUX_LEFTOVER_HOURS:
                    old.append((parts[0], age_h))
        if old:
            findings.append(
                f"{len(old)} tmux session(s) >{TMUX_LEFTOVER_HOURS}h "
                f"(e.g. {old[0][0]} {old[0][1]:.0f}h)")
    # screen sockets
    screen_dir = HOME / ".screen"
    if screen_dir.is_dir():
        old_scr = []
        for s in screen_dir.glob("S-*"):
            try:
                age_h = (NOW - s.stat().st_mtime) / 3600
            except Exception:
                continue
            if age_h > SCREEN_LEFTOVER_HOURS:
                old_scr.append((s.name, age_h))
        if old_scr:
            findings.append(
                f"{len(old_scr)} screen socket(s) >{SCREEN_LEFTOVER_HOURS}h "
                f"(e.g. {old_scr[0][0]})")
    # transient task units still active > TRANSIENT_UNIT_HOURS —
    # runner-agent/devin-dispatch spawn devin-task-*/runner-*/run-r*
    # via `systemd-run --user --collect`; a day-old live one is a stuck
    # or orphaned task. FragmentPath empty = transient (excludes legit
    # units like runner-agent.service that share the runner- prefix).
    units = _sh(["systemctl", "--user", "list-units", "--type=service,scope",
                 "--state=active", "--no-legend", "--plain"],
                timeout=15)
    transient = []
    for line in units.splitlines():
        name = line.split()[0] if line.split() else ""
        base = name.rsplit(".", 1)[0]
        if (base.startswith("devin-task-") or base.startswith("runner-")
                or base.startswith("run-r")):
            frag = _sh(["systemctl", "--user", "show", name,
                        "-p", "FragmentPath", "--value"],
                       timeout=10).strip()
            if not frag:
                transient.append(name)
    for name in transient[:20]:
        ts = _sh(["systemctl", "--user", "show", name,
                  "-p", "ActiveEnterTimestamp", "--value"],
                 timeout=10).strip()
        # "Sat 2026-01-02 05:10:00 +07" — parse the datetime tail
        m = re.search(r"(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})"
                      r"\s*([+-]\d{2})?", ts)
        if not m:
            continue
        try:
            dt = datetime.strptime(m.group(1), "%Y-%m-%d %H:%M:%S")
            off = m.group(2) or "+07"
            sign = 1 if off[0] == "+" else -1
            dt = dt.replace(tzinfo=timezone(
                timedelta(hours=sign * int(off[1:3]),
                          minutes=sign * int(off[3:5]))))
            age_h = (datetime.now(timezone.utc)
                     - dt.astimezone(timezone.utc)).total_seconds() / 3600
        except Exception:
            continue
        if age_h > TRANSIENT_UNIT_HOURS:
            findings.append(
                f"transient unit {name} active {age_h:.0f}h "
                f">{TRANSIENT_UNIT_HOURS}h — stuck/orphaned task?")
    # outbound ssh client tunnels/masters started by sessions
    tunnels = []
    for e, a in procs:
        if e <= SSH_TUNNEL_HOURS * 3600:
            continue
        if not re.search(r"\bssh\s", a) or a.startswith("sshd:"):
            continue
        if not re.search(r"\s-[NLDw]\b|\s-N\b|\s-L\b|\s-R\b|\s-D\b|"
                         r"\s-w\b", a):
            continue
        if "grep" in a.split()[0:1]:
            continue
        tunnels.append((e, a[:140]))
    if tunnels:
        tunnels.sort(reverse=True)
        findings.append(
            f"{len(tunnels)} outbound ssh tunnel/master process(es) "
            f">{SSH_TUNNEL_HOURS}h (e.g. {tunnels[0][1]!r})")
    return findings


# --- emit + dedupe --------------------------------------------------------

def _load_state() -> dict:
    try:
        st = json.loads(STATE.read_text())
        return st if isinstance(st, dict) else {}
    except Exception:
        return {}


def _save_state(st: dict) -> None:
    if DRY:
        return
    try:
        STATE.parent.mkdir(parents=True, exist_ok=True)
        tmp = STATE.with_suffix(".tmp")
        tmp.write_text(json.dumps(st))
        tmp.replace(STATE)
    except Exception as e:
        print(f"state write failed: {e}", file=sys.stderr)


def should_emit(state: dict, label: str, sig: str,
                gauge: bool = False) -> bool:
    """Dedupe: anomaly findings re-emit when their signature is new or
    its last emit is older than REPEAT_DAYS; gauges at most once per
    GAUGE_REPEAT_DAYS. State is per-(label,sig) so multiple findings
    under one label don't evict each other."""
    rec = state.get(label) or {}
    if gauge:
        return (NOW - float(rec.get("gauge_last") or 0)
                ) > GAUGE_REPEAT_DAYS * 86400
    last = float((rec.get("sigs") or {}).get(sig) or 0)
    return not last or (NOW - last) > REPEAT_DAYS * 86400


def mark_emitted(state: dict, label: str, sig: str,
                 gauge: bool = False) -> None:
    rec = state.setdefault(label, {})
    if gauge:
        rec["gauge_last"] = NOW
        return
    sigs = rec.setdefault("sigs", {})
    sigs[sig] = NOW
    if len(sigs) > 60:   # bound state — drop oldest signatures
        for k, _ in sorted(sigs.items(), key=lambda kv: kv[1])[:20]:
            sigs.pop(k, None)


def emit(text: str, label: str, priority: str = "low") -> bool:
    if DRY:
        print(f"[dry] would emit {label}: {text[:120]}")
        return True
    body = json.dumps({
        "label": label, "text": text, "priority": priority,
        "tags": ["hygiene", "session-close-audit"],
        "session": "session-hygiene-audit", "owner": "tony",
    }).encode()
    req = urllib.request.Request(
        API + "/inbox", data=body,
        headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            r.read()
        return True
    except Exception as e:
        print(f"inbox emit FAILED ({label}): {e}", file=sys.stderr)
        return False


def _finding(label: str, text: str, state: dict,
             priority: str = "low", gauge: bool = False,
             sig: str | None = None) -> bool:
    if sig is None:
        # default sig strips digits — count/age churn ("12 stashes" ->
        # "13 stashes", "oldest 2026-09-28") is the same finding class,
        # not a new anomaly worth a fresh inbox file
        sig = hashlib.sha1(
            re.sub(r"\d+", "#", text).encode()).hexdigest()[:12]
    if not should_emit(state, label, sig, gauge=gauge):
        return False
    if emit(f"[{HOST}] {text} — session-close tidy-up territory; "
            f"see finish-and-close skill", label, priority):
        mark_emitted(state, label, sig, gauge=gauge)
        return True
    return False


def main() -> int:
    state = _load_state()
    fired = 0
    # (label, fn, priority, gauge)
    anomaly_checks = [
        ("session-hygiene-stashes", check_stashes, "medium"),
        ("session-hygiene-conflicts", check_conflict_files, "low"),
        ("session-hygiene-worktrees", check_worktrees, "low"),
        ("session-hygiene-stale-checkout", check_behind, "medium"),
    ]
    for label, fn, pri in anomaly_checks:
        try:
            findings = fn()
        except Exception as e:
            print(f"check {label} errored: {e}", file=sys.stderr)
            continue
        for f in findings:
            fired += _finding(label, f, state, pri)
    # untracked exec checkouts — per-checkout findings with path-set sigs
    try:
        for text, sig in check_untracked_exec():
            fired += _finding("session-hygiene-untracked-exec", text,
                              state, "low", sig=sig)
    except Exception as e:
        print(f"check untracked-exec errored: {e}", file=sys.stderr)
    # worktree-gc coverage: anomalies + weekly gauge
    try:
        anomalies, gauges = check_gc_coverage()
        for f in anomalies:
            fired += _finding("session-hygiene-gc-coverage", f, state,
                              "medium")
        for f in gauges:
            fired += _finding("session-hygiene-gc-livegap", f, state,
                              "low", gauge=True)
    except Exception as e:
        print(f"check gc-coverage errored: {e}", file=sys.stderr)
    # canonical-doc drift spot-check — aggregated: one inbox entry per
    # host per run (per-doc emits would spam ~15 files on first run)
    try:
        drift = check_doc_drift()
        if drift:
            top = "; ".join(drift[:5])
            more = f" +{len(drift) - 5} more" if len(drift) > 5 else ""
            # sig strips volatile dates — a ref that keeps getting
            # recommitted must not re-alert daily; the flagged
            # doc+ref pair is the stable identity
            sig_src = sorted(re.sub(r"\(committed [^)]*\)", "", f)
                            for f in drift)
            sig = hashlib.sha1("\n".join(sig_src).encode()
                               ).hexdigest()[:12]
            fired += _finding(
                "session-hygiene-doc-drift",
                f"{len(drift)} verified doc(s) drift vs repo refs — "
                f"{top}{more}", state, "low", sig=sig)
    except Exception as e:
        print(f"check doc-drift errored: {e}", file=sys.stderr)
    # remote-side leftovers
    try:
        for f in check_remote_leftovers():
            fired += _finding("session-hygiene-remote-leftovers", f,
                              state, "low")
    except Exception as e:
        print(f"check remote-leftovers errored: {e}", file=sys.stderr)
    _save_state(state)
    print(f"session-hygiene-audit[{HOST}]: {fired} signal(s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
