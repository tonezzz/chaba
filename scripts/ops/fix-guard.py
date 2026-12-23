#!/usr/bin/env python3
"""fix-guard — detect merge commits that silently drop lines added by
recent fix commits (card merge-revert-fix-loss-detector / OPS-2706,
spec option c).

Motivating incident (2026-12-19): manual merge 9172b0a0ed9 resolved
ssot.jobs.yml conflicts by taking the pre-fix side and silently
reverted all 6 litellm path fixes from d7d3a0e2514 ~40min after they
landed; opencode-models-sync kept failing until the fix was re-applied
twice. The jobs-union merge driver was also fixed (d476292b1f6, proper
3-way per-entry arbitration) — this check is the DETECTION layer for
any remaining revert path (manual merges, stale-branch rebases, future
drivers).

For every first-parent merge commit M on the scanned ref whose
committer date falls inside the window (default 24h):

  1. side commits = `git rev-list <P1> ^<P2> [^<P3>...]` restricted to
     the window and the scoped pathspecs — everything on the
     mainline/first-parent side the merge had to preserve.
  2. fix commits = side commits whose subject matches FIX_RE (or ALL
     side commits with --all-commits).
  3. protected lines = every `+` line those commits added in scoped,
     non-generated files, filtered to lines still present in P1's tree
     (a line a later mainline commit already removed is not this
     merge's revert).
  4. dropped = protected lines absent from M's version of the file.
     Set-membership semantics per the spec: a line counts as present
     if its content appears anywhere in the file.

Scoped paths (the merge-hot paths per the card spec):
  docs/ssot/infrastructure/ssot.jobs.yml, scripts/, ansible/
Generated/vendored paths are excluded (*/generated/*, node_modules,
__pycache__, *.min.js/*.min.css/*.pyc) — merges legitimately rewrite
those.

Reporting: findings post to the board-api digest card `merge-fix-guard`
(created in review/triage on first finding, commented once per NEW
 dropped line keyed by sha1 in ~/.local/state/fix-guard.json, moved to
done when the window is clean or every dropped line is present again
on the ref tip). Exit code: 1 when previously-unreported findings were
posted this run (one failure blip per incident, not per window), 0
otherwise; with --no-board/--json, 1 whenever any findings exist.

Usage:
  fix-guard.py [--repo PATH] [--ref origin/master] [--window-hours 24]
              [--since ISO] [--max-merges 60] [--max-side-commits 400]
              [--all-commits] [--json] [--no-board]

Env: FIX_GUARD_STATE (state file), FIX_GUARD_REPO, BOARD_API/RUNNER_API
(board-api base, default https://idc03.taila0626a.ts.net:10000).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]

# Merge-hot paths per the card spec. ssot.jobs.yml is the file that
# actually got reverted twice on 2026-12-19.
SCOPED_PATHSPECS = [
    "docs/ssot/infrastructure/ssot.jobs.yml",
    "scripts",
    "ansible",
]

# Vendored/generated content legitimately rewritten by merges — never a
# 'fix signature'. Path parts matched exactly; suffixes matched on the
# basename.
_EXCLUDED_PARTS = {"generated", "node_modules", "__pycache__"}
_EXCLUDED_SUFFIXES = (".min.js", ".min.css", ".pyc")

FIX_RE = re.compile(
    r"\b(fix|fixes|fixed|fixing|hotfix|bugfix|bug[ -]fix|repair|"
    r"repaired|repairs|reapply|re-appl\w*|revert\w*|patch|"
    r"correct\w*|restor\w*|reinstat\w*)\b",
    re.IGNORECASE,
)

CARD_ID = "merge-fix-guard"
STATE = Path(os.environ.get(
    "FIX_GUARD_STATE",
    Path.home() / ".local/state/fix-guard.json")).expanduser()
BOARD_API = (os.environ.get("BOARD_API") or os.environ.get("RUNNER_API")
             or "https://idc03.taila0626a.ts.net:10000").rstrip("/")

GIT_TIMEOUT = 60


def is_scoped(path: str) -> bool:
    """Inside the card's merge-hot scope AND not a generated/vendored
    file. Mirrors SCOPED_PATHSPECS (git pathspecs) as plain prefixes —
    'scripts'/'ansible' match the dir recursively, the jobs manifest is
    an exact file."""
    if not (path == SCOPED_PATHSPECS[0]
            or path.startswith("scripts/") or path == "scripts"
            or path.startswith("ansible/") or path == "ansible"):
        return False
    parts = path.split("/")
    if any(p in _EXCLUDED_PARTS for p in parts[:-1]):
        return False
    if path.endswith(_EXCLUDED_SUFFIXES):
        return False
    return True


def git(repo: Path, *args: str, timeout: int = GIT_TIMEOUT) -> str:
    r = subprocess.run(
        ["git", "-C", str(repo), *args],
        capture_output=True, text=True, timeout=timeout)
    if r.returncode != 0:
        raise RuntimeError(
            f"git {' '.join(args)} rc={r.returncode}: "
            f"{r.stderr.strip()[:300]}")
    return r.stdout


def git_ok(repo: Path, *args: str, timeout: int = GIT_TIMEOUT) -> bool:
    r = subprocess.run(
        ["git", "-C", str(repo), *args],
        capture_output=True, text=True, timeout=timeout)
    return r.returncode == 0


def resolve_repo(arg: str | None) -> Path:
    if arg:
        return Path(arg).expanduser().resolve()
    env = os.environ.get("FIX_GUARD_REPO")
    if env:
        return Path(env).expanduser().resolve()
    try:
        top = subprocess.run(
            ["git", "rev-parse", "--show-toplevel"],
            capture_output=True, text=True, timeout=10)
        if top.returncode == 0:
            return Path(top.stdout.strip()).resolve()
    except Exception:
        pass
    return REPO


def try_fetch(repo: Path, ref: str) -> None:
    """Best-effort fetch of the scanned ref's remote branch. The served
    checkout safe-pulls every ~15min anyway; a fetch failure must never
    fail the check — we scan whatever ref is already local."""
    if not ref.startswith("origin/"):
        return
    branch = ref.split("/", 1)[1]
    try:
        subprocess.run(
            ["git", "-C", str(repo), "fetch", "--quiet", "origin", branch],
            capture_output=True, text=True, timeout=45)
    except Exception:
        pass


def merge_commits(repo: Path, ref: str, since: str, max_merges: int):
    """-> [(sha, committer_iso, subject)] newest-first, first-parent
    merges on <ref> since <since>."""
    out = git(repo, "log", "--first-parent", "--merges",
              f"--since={since}", f"-n{max_merges}",
              "--format=%H%x09%cI%x09%s", ref)
    rows = []
    for line in out.splitlines():
        parts = line.split("\t", 2)
        if len(parts) == 3:
            rows.append((parts[0], parts[1], parts[2]))
    return rows


def parents_of(repo: Path, sha: str) -> list[str]:
    parts = git(repo, "rev-list", "--parents", "-n1", sha).split()
    return parts[1:]


def side_commits(repo: Path, p1: str, others: list[str], since: str,
                 limit: int) -> list[str]:
    """Commits reachable from P1 but not from any other merge parent,
    inside the window, touching scoped pathspecs."""
    revs = [p1] + [f"^{p}" for p in others]
    out = git(repo, "rev-list", f"--since={since}", f"-n{limit}",
              *revs, "--", *SCOPED_PATHSPECS)
    return [s for s in out.split() if s]


def subjects(repo: Path, shas: list[str]) -> dict[str, str]:
    """sha -> subject, batched via git log --no-walk."""
    result: dict[str, str] = {}
    for i in range(0, len(shas), 100):
        chunk = shas[i:i + 100]
        out = git(repo, "log", "--no-walk=unsorted",
                  "--format=%H%x09%s", *chunk)
        for line in out.splitlines():
            sha, _, subj = line.partition("\t")
            result[sha] = subj
    return result


def added_lines(repo: Path, sha: str) -> dict[str, set[str]]:
    """-> {path: {added line contents}} for one commit, scoped +
    non-generated files only. Diff is vs first parent so merge commits
    (rare as 'fixes') contribute their mainline-side delta."""
    out = git(repo, "show", "--first-parent", "--format=",
              "--unified=0", sha, "--", *SCOPED_PATHSPECS)
    added: dict[str, set[str]] = {}
    cur = None
    for line in out.splitlines():
        if line.startswith("+++ b/"):
            cur = line[6:]
            if is_scoped(cur):
                added.setdefault(cur, set())
            else:
                cur = None
        elif line.startswith("diff --git "):
            cur = None
        elif cur is not None and line.startswith("+") and not \
                line.startswith("+++"):
            text = line[1:].rstrip()
            if text:
                added[cur].add(text)
    return {p: ls for p, ls in added.items() if ls}


def file_lines(repo: Path, rev: str, path: str,
               cache: dict) -> set[str] | None:
    """-> set of rstripped line contents in <rev>:<path>, or None when
    the file does not exist at that rev."""
    key = (rev, path)
    if key in cache:
        return cache[key]
    r = subprocess.run(
        ["git", "-C", str(repo), "show", f"{rev}:{path}"],
        capture_output=True, text=True, timeout=GIT_TIMEOUT)
    if r.returncode != 0:
        cache[key] = None
        return None
    lines = {ln.rstrip() for ln in r.stdout.splitlines()}
    cache[key] = lines
    return lines


def analyze(repo: Path, ref: str, since: str,
            max_merges: int, max_side: int,
            all_commits: bool) -> list[dict]:
    """Scan first-parent merges on <ref> since <since>; return findings
    (one per merge+file that dropped protected lines)."""
    merges = merge_commits(repo, ref, since, max_merges)
    findings: list[dict] = []
    line_cache: dict[str, dict[str, set[str]]] = {}
    blob_cache: dict = {}

    for msha, mdate, msubj in merges:
        parents = parents_of(repo, msha)
        if len(parents) < 2:
            continue
        p1, others = parents[0], parents[1:]
        try:
            side = side_commits(repo, p1, others, since, max_side)
        except RuntimeError:
            continue
        if not side:
            continue
        subj_map = subjects(repo, side)
        fix = [c for c in side
               if all_commits or FIX_RE.search(subj_map.get(c, ""))]
        if not fix:
            continue
        # protected[file] = {line: {fix_commit_shas}}
        protected: dict[str, dict[str, set[str]]] = {}
        for c in fix:
            if c not in line_cache:
                try:
                    line_cache[c] = added_lines(repo, c)
                except RuntimeError:
                    line_cache[c] = {}
            for path, lines in line_cache[c].items():
                slot = protected.setdefault(path, {})
                for ln in lines:
                    slot.setdefault(ln, set()).add(c)
        if not protected:
            continue

        for path, lines_map in sorted(protected.items()):
            p1_lines = file_lines(repo, p1, path, blob_cache)
            if p1_lines is None:
                continue  # file gone on mainline before the merge —
                # not this merge's revert
            landed = {ln for ln in lines_map if ln in p1_lines}
            if not landed:
                continue
            m_lines = file_lines(repo, msha, path, blob_cache)
            dropped = landed - (m_lines or set())
            if not dropped:
                continue
            tip_lines = file_lines(repo, ref, path, blob_cache)
            still_missing = (dropped - tip_lines) if tip_lines else dropped
            fix_shas = sorted({c for ln in dropped
                               for c in lines_map[ln]})
            findings.append({
                "merge": msha,
                "merge_subject": msubj,
                "merge_date": mdate,
                "file": path,
                "dropped": sorted(dropped),
                "dropped_count": len(dropped),
                "still_missing_tip": len(still_missing),
                "fix_commits": fix_shas,
            })
    return findings


def finding_keys(f: dict) -> list[str]:
    return [
        hashlib.sha1(
            f"{f['merge']}:{f['file']}:{ln}".encode()).hexdigest()[:16]
        for ln in f["dropped"]
    ]


def load_state() -> dict:
    try:
        return json.loads(STATE.read_text())
    except Exception:
        return {}


def save_state(st: dict) -> None:
    try:
        STATE.parent.mkdir(parents=True, exist_ok=True)
        STATE.write_text(json.dumps(st, indent=1))
    except Exception as e:
        sys.stderr.write(f"fix-guard: state write failed: {e}\n")


# ------------------------------------------------------------ board-api
def api(path: str, body: dict | None = None, timeout: int = 30):
    url = f"{BOARD_API}{path}"
    try:
        if body is None:
            req = urllib.request.Request(url, headers={
                "User-Agent": "fix-guard/1.0"})
        else:
            req = urllib.request.Request(
                url, data=json.dumps(body).encode(),
                headers={"Content-Type": "application/json",
                         "User-Agent": "fix-guard/1.0"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            try:
                return r.status, json.loads(r.read() or b"{}"), ""
            except Exception:
                return r.status, {}, ""
    except urllib.error.HTTPError as e:
        try:
            payload = json.loads(e.read() or b"{}")
        except Exception:
            payload = {}
        return e.code, payload, str(payload.get("error") or e)
    except Exception as e:
        return 0, None, f"{type(e).__name__}: {e}"


def post(path: str, body: dict) -> tuple[bool, str]:
    # board-api write lock saturates transiently (kanban-commit races) —
    # retry briefly rather than dropping the alert.
    msg = ""
    for attempt in range(4):
        st, payload, err = api(path, body)
        if st == 200 and isinstance(payload, dict) and payload.get("ok"):
            return True, str(payload.get("message") or "")
        msg = f"http {st}: {err or payload}"
        if "lock saturated" not in msg and "503" not in msg:
            break
        time.sleep(5 * (attempt + 1))
    return False, msg


def card_column(card_id: str) -> str:
    st, payload, _ = api(f"/card/{card_id}")
    if st == 404:
        return "missing"
    if st != 200 or not isinstance(payload, dict) or "card" not in payload:
        return "error"
    return (payload.get("card") or {}).get("column") or "backlog"


def comment(card_id: str, text: str) -> bool:
    ok, msg = post("/comment", {"id": card_id, "from": "chaba",
                                "text": text[:3900]})
    if not ok:
        sys.stderr.write(f"fix-guard: comment failed: {msg}\n")
    return ok


def ensure_card() -> bool:
    col = card_column(CARD_ID)
    if col == "missing":
        body = {
            "id": CARD_ID,
            "title": "Merge fix-guard — merges dropping recent fix lines",
            "column": "review",
            "review_kind": "triage",
            "program": "chaba-ci",
            "priority": "high",
            "tags": ["ops", "git", "merge", "ci", "fix-guard"],
            "brief": ("scripts/ops/fix-guard.py (card "
                      "merge-revert-fix-loss-detector, OPS-2706 option "
                      "c) scans first-parent merges on origin/master and "
                      "flags any merge whose tree drops lines that "
                      "recent fix commits added in "
                      "docs/ssot/infrastructure/ssot.jobs.yml, scripts/ "
                      "or ansible/ (non-generated). Each comment names "
                      "the merge, the file, the dropped lines and the "
                      "fix commits that added them. The card auto-closes "
                      "when the scan window is clean or every dropped "
                      "line is present again on master."),
            "note": ("Detection-only lane — it never rewrites history. "
                     "A finding means a merge resolution took the "
                     "pre-fix side; re-apply the named fix commits or "
                     "hand-resolve. Generated by fix-guard."),
            "help": ("Reproduce: python3 scripts/ops/fix-guard.py "
                     "--repo <checkout> --ref origin/master "
                     "--window-hours 48 --no-board --json"),
            "text": "auto-card from fix-guard",
            "from": "chaba",
        }
        ok, msg = post("/card", body)
        if ok or "already exists" in msg:
            return True
        sys.stderr.write(f"fix-guard: card create failed: {msg}\n")
        return False
    if col in ("done", "archive"):
        ok, msg = post("/action", {"id": CARD_ID, "do": "move",
                                   "column": "review", "from": "chaba"})
        if ok:
            return True
        sys.stderr.write(f"fix-guard: reopen failed: {msg}\n")
        return False
    return col in ("backlog", "doing", "review")


def incident_comment(findings: list[dict], label: str) -> str:
    by_merge: dict[str, list[dict]] = {}
    for f in findings:
        by_merge.setdefault(f["merge"], []).append(f)
    lines = [f"[fix-guard {label}] {len(findings)} file-drop(s) across "
             f"{len(by_merge)} merge(s):"]
    for msha, fs in sorted(by_merge.items(),
                           key=lambda kv: kv[1][0]["merge_date"]):
        f0 = fs[0]
        lines.append(
            f"- merge {msha[:10]} ({f0['merge_date'][:16]}): "
            f"{f0['merge_subject'][:90]}")
        for f in fs:
            sample = "; ".join(repr(x[:90]) for x in f["dropped"][:3])
            if f["dropped_count"] > 3:
                sample += f" (+{f['dropped_count'] - 3} more)"
            fixes = ", ".join(c[:10] for c in f["fix_commits"][:4])
            tip = ("STILL MISSING on tip" if f["still_missing_tip"]
                   else "restored on tip")
            lines.append(
                f"  - {f['file']}: dropped {f['dropped_count']} line(s) "
                f"[{tip}] — {sample}")
            lines.append(f"    fix commits: {fixes}")
    lines.append("Re-apply the named fix commits (or hand-resolve the "
                 "merge) — detection only, nothing was rewritten.")
    return "\n".join(lines)


def report(findings: list[dict], label: str,
           board: bool) -> tuple[bool, int]:
    """-> (new_findings_posted, rc)."""
    st = load_state()
    seen = st.setdefault("seen", {})
    keys = {k for f in findings for k in finding_keys(f)}
    new_keys = keys - set(seen)
    new_findings = [f for f in findings
                    if set(finding_keys(f)) & new_keys]

    posted = False
    if board:
        col = card_column(CARD_ID)
        card_open = col in ("backlog", "doing", "review")
        unresolved = any(f["still_missing_tip"] for f in findings)
        if new_findings:
            if ensure_card() and comment(
                    CARD_ID, incident_comment(new_findings, label)):
                posted = True
                for k in new_keys:
                    seen[k] = label
        elif card_open and (not findings or not unresolved):
            # window clean, or every dropped line is back on the tip —
            # the incident is resolved; close the digest card.
            if comment(CARD_ID,
                       f"[fix-guard {label}] scan window clean — "
                       f"closing. (findings={len(findings)}, "
                       f"unresolved={unresolved})"):
                ok, _ = post("/action", {"id": CARD_ID, "do": "move",
                                         "column": "done",
                                         "from": "chaba"})
                if not ok:
                    sys.stderr.write(
                        "fix-guard: card close failed\n")
        # prune seen keys not seen in this scan and older than 30d is
        # overkill — keys are tiny; cap the map instead.
        if len(seen) > 20000:
            st["seen"] = dict(list(seen.items())[-10000:])
        save_state(st)
    return posted, (1 if (posted if board else findings) else 0)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--repo", default=None,
                    help="git repo to scan (default: cwd toplevel, "
                         "FIX_GUARD_REPO, or the script's repo)")
    ap.add_argument("--ref", default="origin/master",
                    help="ref to scan first-parent merges on")
    ap.add_argument("--window-hours", type=float, default=24.0,
                    help="merge + fix-commit window (default 24h)")
    ap.add_argument("--since", default=None,
                    help="override window start (git-parseable date)")
    ap.add_argument("--max-merges", type=int, default=60)
    ap.add_argument("--max-side-commits", type=int, default=400,
                    help="cap on P1-side commits examined per merge")
    ap.add_argument("--all-commits", action="store_true",
                    help="treat EVERY P1-side commit as a fix (broad "
                         "mode — more false positives, for tuning)")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--no-board", action="store_true",
                    help="detect + print only; no board-api writes, "
                         "no state writes")
    args = ap.parse_args()

    repo = resolve_repo(args.repo)
    ref = args.ref
    if not git_ok(repo, "rev-parse", "--verify", f"{ref}^{{commit}}"):
        print(f"fix-guard: ref {ref} not found in {repo}",
              file=sys.stderr)
        return 2
    try_fetch(repo, ref)

    if args.since:
        since = args.since
        label = f"since {args.since}"
    else:
        since = (datetime.now(timezone.utc)
                 - timedelta(hours=args.window_hours)
                 ).strftime("%Y-%m-%dT%H:%M:%S+00:00")
        label = f"{args.window_hours:g}h window"

    findings = analyze(repo, ref, since, args.max_merges,
                       args.max_side_commits, args.all_commits)

    if args.json:
        print(json.dumps({"repo": str(repo), "ref": ref,
                          "since": since, "findings": findings},
                         indent=2))
    else:
        if findings:
            print(incident_comment(findings, label))
        else:
            print(f"fix-guard: clean — no merge in {label} on {ref} "
                  f"dropped recent fix lines ({repo})")

    if args.no_board:
        return 1 if findings else 0
    posted, rc = report(findings, label, board=True)
    if posted:
        print(f"fix-guard: posted {len(findings)} finding(s) to "
              f"card {CARD_ID}", file=sys.stderr)
    return rc


if __name__ == "__main__":
    sys.exit(main())
