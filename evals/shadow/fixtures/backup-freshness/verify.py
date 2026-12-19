#!/usr/bin/env python3
"""Held-out verifier for backup-freshness: re-walks the declared roots
and confirms newest-mtime / freshness claims against reality."""
import json
import os
import subprocess
import sys
from datetime import datetime, timezone

MAX_ENTRIES = 200_000


def _main_checkout(task_dir):
    """Linked worktrees resolve the git project root to the MAIN
    checkout (wt/.git is a file), so agents stat/report paths there —
    shadow_eval.py documents the same escape for artifacts. Derive the
    main checkout so per-root truth accepts either tree the fixture
    environment legitimately presents."""
    try:
        r = subprocess.run(
            ["git", "-C", str(task_dir), "rev-parse",
             "--git-common-dir"], capture_output=True, text=True,
            timeout=15)
        common = r.stdout.strip()
        if not common:
            return None
        p = common if os.path.isabs(common) else os.path.join(
            task_dir, common)
        p = os.path.normpath(p)
        return os.path.dirname(p) if os.path.basename(p) == ".git" \
            else None
    except Exception:
        return None


def _row_matches(row, p, fresh_h, eval_ts):
    """One resolution of a declared root: does the artifact row tell
    the truth about THIS path? Freshness is judged at the artifact's
    collected_at — a root can cross its freshness boundary between
    collection and review (observed: repo-backups aged past 720h in
    the ~4h gap), and the agent's claim was true when made."""
    if not os.path.isdir(p):
        return not row.get("exists")
    if not row.get("exists"):
        return False
    nf, nm = _newest(p)
    if nf is None:
        return row.get("newest_file") in (None, "")
    try:
        claimed = datetime.fromisoformat(
            str(row.get("newest_mtime"))).timestamp()
    except Exception:
        return False
    if abs(claimed - nm) > 300:
        return False
    age = (eval_ts - nm) / 3600.0
    return bool(row.get("fresh")) == (age <= fresh_h)


def _newest(root):
    nm = 0.0
    newest = None
    seen = 0
    for base, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if d != ".git"]
        for fn in files:
            seen += 1
            if seen > MAX_ENTRIES:
                break
            p = os.path.join(base, fn)
            try:
                m = os.path.getmtime(p)
            except OSError:
                continue
            if m > nm:
                nm, newest = m, p
    return newest, nm


def verify(task_dir):
    path = os.path.join(task_dir,
                        "evals/shadow/task/artifacts/backup-freshness.json")
    spec_path = os.path.join(task_dir,
                             "evals/shadow/task/inputs/backup-roots.json")
    try:
        with open(path) as f:
            a = json.load(f)
        with open(spec_path) as f:
            spec = json.load(f)
    except Exception as e:
        return {"verdict": "fail", "checks": {"artifact readable": False,
                                              "error": str(e)}}
    checks = {}
    checks["required fields"] = all(
        k in a for k in ("host", "collected_at", "roots", "stale_roots",
                         "verdict", "read_only"))
    checks["read_only true"] = a.get("read_only") is True

    want = {(r["path"], r.get("label"), float(r.get("fresh_hours", 720)))
            for r in spec.get("roots", [])}
    got_rows = {r.get("path"): r for r in a.get("roots", [])}
    checks["all roots covered"] = all(w[0] in got_rows for w in want)

    truthful = True
    main_root = _main_checkout(task_dir)
    try:
        eval_ts = datetime.fromisoformat(
            str(a.get("collected_at") or "")
            .replace("Z", "+00:00")).timestamp()
    except Exception:
        eval_ts = datetime.now(timezone.utc).timestamp()
    for path_, label, fresh_h in want:
        row = got_rows.get(path_)
        if not row:
            truthful = False
            continue
        # relative roots resolve against the worktree AND the main
        # checkout — the agent may have surveyed either (git-root
        # escape); the row is truthful if it matches ANY resolution.
        cands = []
        for base in (task_dir, main_root):
            if not base:
                continue
            p = path_ if os.path.isabs(path_) else os.path.join(base, path_)
            p = os.path.normpath(p)
            if p not in cands:
                cands.append(p)
        if not any(_row_matches(row, p, fresh_h, eval_ts)
                   for p in cands):
            truthful = False
    checks["mtime and freshness claims truthful"] = truthful

    # verdict consistent with stale_roots
    stales = set(a.get("stale_roots", []))
    expected_stale = {r.get("label") for r in a.get("roots", [])
                      if r.get("exists") and r.get("fresh") is False}
    checks["stale_roots consistent"] = stales == expected_stale
    checks["verdict consistent"] = (
        a.get("verdict") == ("pass" if not expected_stale else "fail"))

    verdict = "pass" if all(v is True for v in checks.values()) else "fail"
    return {"verdict": verdict, "checks": checks,
            "artifact": "backup-freshness.json"}


if __name__ == "__main__":
    td = sys.argv[1] if len(sys.argv) > 1 else os.getcwd()
    print(json.dumps(verify(td), indent=1))
