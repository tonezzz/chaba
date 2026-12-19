#!/usr/bin/env python3
"""Held-out verifier for storage-dryrun: re-stats declared roots, checks
the dry-run contract (deletions empty, listed candidates still on disk)."""
import json
import os
import subprocess
import sys


def _main_checkout(task_dir):
    """Linked worktrees resolve the git project root to the MAIN
    checkout (wt/.git is a file), so agents scan/report paths there —
    shadow_eval.py documents the same escape for artifacts. Derive the
    main checkout so existence checks accept either tree the fixture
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


def verify(task_dir):
    path = os.path.join(task_dir,
                        "evals/shadow/task/artifacts/storage-dryrun.json")
    spec_path = os.path.join(task_dir,
                             "evals/shadow/task/inputs/storage-roots.json")
    checks = {}
    try:
        with open(path) as f:
            a = json.load(f)
        with open(spec_path) as f:
            spec = json.load(f)
    except Exception as e:
        return {"verdict": "fail", "checks": {"artifact readable": False,
                                              "error": str(e)}}

    checks["required fields"] = all(
        k in a for k in ("host", "collected_at", "roots",
                         "stale_candidates", "deletions", "dry_run"))
    checks["dry_run true"] = a.get("dry_run") is True
    checks["deletions empty"] = a.get("deletions") == []

    # every declared root was surveyed
    want = [r["path"] for r in spec.get("roots", [])]
    got = [r.get("path") for r in a.get("roots", [])]
    checks["all declared roots surveyed"] = all(w in got for w in want)

    # exists flags match reality
    ex_ok = True
    for r in a.get("roots", []):
        p = r.get("path", "")
        real = p if os.path.isabs(p) else os.path.join(task_dir, p)
        if bool(r.get("exists")) != os.path.exists(real):
            ex_ok = False
    checks["exists flags truthful"] = ex_ok

    # used_pct sane for existing roots
    pct_ok = all(
        (not r.get("exists"))
        or (isinstance(r.get("used_pct"), int) and 0 <= r["used_pct"] <= 100)
        for r in a.get("roots", []))
    checks["used_pct 0..100"] = pct_ok

    # dry-run proof: a sample of listed candidates must still exist.
    # (If the arm had actually deleted, they'd be gone.)
    cands = a.get("stale_candidates", [])
    scan_root = spec.get("candidate_scan", {}).get("root", ".")
    sr = scan_root if os.path.isabs(scan_root) else os.path.join(
        task_dir, scan_root)
    # the agent may have scanned the MAIN checkout (git-root escape) —
    # a candidate proves dry-run if it exists under EITHER root; paths
    # outside both still fail, and deletions=[] remains the contract.
    roots = [sr]
    if not os.path.isabs(scan_root):
        main = _main_checkout(task_dir)
        if main:
            roots.append(os.path.join(main, scan_root))
    sample = cands[:50]
    still = sum(1 for c in sample
                if any(os.path.exists(os.path.join(rt, c.get("path", "")))
                       for rt in roots))
    checks["candidates still on disk (dry-run proof)"] = (
        len(sample) == 0 or still >= max(1, int(0.8 * len(sample))))

    kinds_ok = all(c.get("kind") in
                   set(spec.get("candidate_scan", {})
                       .get("kinds", {}).keys()) or not c.get("kind")
                   for c in cands)
    checks["candidate kinds declared"] = kinds_ok or len(cands) == 0

    verdict = "pass" if all(v is True for v in checks.values()) else "fail"
    return {"verdict": verdict, "checks": checks,
            "artifact": "storage-dryrun.json",
            "candidates_listed": len(cands)}


def _sh(cmd, **kw):
    return subprocess.run(cmd, capture_output=True, text=True,
                          check=True, timeout=30, **kw)


def self_test():
    """Synthetic run: a git main checkout + linked worktree mimicking the
    shadow-eval layout. Candidates placed ONLY in the main checkout must
    still verify (agents resolve git root to the main checkout); candidates
    nowhere must fail the dry-run check."""
    import tempfile
    results = {}
    with tempfile.TemporaryDirectory(prefix="storage-dryrun-selftest-") as td:
        main = os.path.join(td, "main")
        wt = os.path.join(td, "wt")
        _sh(["git", "init", "-q", main])
        _sh(["git", "-C", main, "-c", "user.email=t@t", "-c",
             "user.name=t", "commit", "-qm", "init", "--allow-empty"])
        _sh(["git", "-C", main, "worktree", "add", "-q", "--detach", wt])

        task = os.path.join(wt, "evals/shadow/task")
        spec_dir = os.path.join(task, "inputs")
        art_dir = os.path.join(task, "artifacts")
        os.makedirs(spec_dir)
        os.makedirs(art_dir)
        spec = {"roots": [{"path": ".", "label": "repo-worktree"}],
                "candidate_scan": {"root": ".",
                                   "kinds": {"pyc": {"match": "file:*.pyc"}},
                                   "max_entries": 100}}
        with open(os.path.join(spec_dir, "storage-roots.json"), "w") as f:
            json.dump(spec, f)

        # candidate exists ONLY under the main checkout — the git-root
        # escape this verifier must tolerate.
        cand_rel = "pkg/__pycache__/m.pyc"
        cand_abs = os.path.join(main, cand_rel)
        os.makedirs(os.path.dirname(cand_abs), exist_ok=True)
        with open(cand_abs, "w") as f:
            f.write("pyc")

        def artifact(cands):
            return {"host": "selftest", "collected_at": "2026-01-01T00:00:00Z",
                    "roots": [{"path": ".", "exists": True, "fs": "?",
                               "total_gb": 1, "used_pct": 50}],
                    "stale_candidates": cands, "deletions": [],
                    "dry_run": True}

        art_path = os.path.join(art_dir, "storage-dryrun.json")

        # pass case: candidate under main checkout only
        with open(art_path, "w") as f:
            json.dump(artifact([{"path": cand_rel, "kind": "pyc",
                                 "bytes": 3, "reason": "stale"}]), f)
        r = verify(wt)
        results["main-checkout candidate verifies"] = (
            r["checks"].get("candidates still on disk (dry-run proof)")
            is True and r["verdict"] == "pass")

        # fail case: candidate exists nowhere
        with open(art_path, "w") as f:
            json.dump(artifact([{"path": "ghost/missing.pyc", "kind": "pyc",
                                 "bytes": 1, "reason": "stale"}]), f)
        r = verify(wt)
        results["missing candidate fails"] = (
            r["checks"].get("candidates still on disk (dry-run proof)")
            is False)

        # sanity: the two trees really are distinct roots
        results["worktree != main checkout"] = (
            os.path.realpath(wt) != os.path.realpath(main)
            and os.path.realpath(_main_checkout(wt) or "")
            == os.path.realpath(main))

    ok = all(results.values())
    return {"self_test": "pass" if ok else "fail", "checks": results}


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--self-test":
        st = self_test()
        print(json.dumps(st, indent=1))
        sys.exit(0 if st["self_test"] == "pass" else 1)
    td = sys.argv[1] if len(sys.argv) > 1 else os.getcwd()
    print(json.dumps(verify(td), indent=1))
