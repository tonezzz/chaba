#!/usr/bin/env python3
"""Host-side helper for ansible/playbooks/prune-worktrees.yml."""

import json
import os
import pathlib
import subprocess


def _active_cmdline() -> str:
    try:
        return subprocess.check_output(["ps", "-eo", "args"], text=True, stderr=subprocess.DEVNULL)
    except Exception:
        return ""


def _base_ref(repo: pathlib.Path) -> str:
    for ref in ("origin/master", "origin/main"):
        r = subprocess.run(
            ["git", "-C", str(repo), "rev-parse", "--verify", ref],
            capture_output=True,
        )
        if r.returncode == 0:
            return ref
    return "HEAD"


def _list_worktrees(repo: pathlib.Path) -> list[dict]:
    out = subprocess.check_output(
        ["git", "-C", str(repo), "worktree", "list", "--porcelain"],
        text=True,
    )
    wts, cur = [], {}
    for line in out.splitlines() + [""]:
        if not line.strip():
            if cur:
                wts.append(cur)
                cur = {}
        elif line.startswith("worktree "):
            cur["path"] = line[9:]
        elif line.startswith("branch "):
            cur["branch"] = line[7:].replace("refs/heads/", "")
        elif line == "detached":
            cur["branch"] = "DETACHED"
    return wts


def main() -> None:
    apply_mode = os.environ.get("PRUNE_APPLY", "0") == "1"
    repos = [os.path.expandvars(r) for r in os.environ.get("PRUNE_REPOS", "").split(":") if r]
    protected = [p for p in os.environ.get("PROTECTED_CONTAINS", "").split(":") if p]
    ps_text = _active_cmdline()

    candidates, removed, skipped_protected_or_active, missing_pruned = [], [], [], []

    for repo_str in repos:
        repo = pathlib.Path(repo_str)
        if not (repo / ".git").exists():
            continue
        base = _base_ref(repo)
        wts = _list_worktrees(repo)
        if len(wts) <= 1:
            continue

        has_missing = False
        for w in wts[1:]:
            wt_path = w["path"]
            branch = w.get("branch", "DETACHED")
            if any(pat in wt_path for pat in protected):
                skipped_protected_or_active.append(wt_path)
                continue
            p = pathlib.Path(wt_path)
            if not p.exists():
                has_missing = True
                continue
            if wt_path in ps_text:
                skipped_protected_or_active.append(wt_path)
                continue
            st = subprocess.check_output(
                ["git", "-C", wt_path, "status", "--porcelain"], text=True
            ).strip()
            ahead = subprocess.check_output(
                ["git", "-C", wt_path, "rev-list", "--count", f"{base}..HEAD"], text=True
            ).strip()
            if st or ahead != "0":
                continue
            candidates.append({"repo": repo.name, "path": wt_path, "branch": branch})
            if apply_mode:
                subprocess.check_call(["git", "-C", str(repo), "worktree", "remove", wt_path])
                if branch not in ("DETACHED", "master", "main"):
                    subprocess.run(
                        ["git", "-C", str(repo), "branch", "-d", branch],
                        capture_output=True,
                    )
                removed.append(wt_path)

        if has_missing:
            if apply_mode:
                subprocess.check_call(["git", "-C", str(repo), "worktree", "prune"])
            missing_pruned.append(repo.name)

    print(json.dumps({
        "mode": "apply" if apply_mode else "dry-run",
        "candidate_count": len(candidates),
        "removed_count": len(removed),
        "missing_prune_repos": missing_pruned,
        "skipped_protected_or_active": len(skipped_protected_or_active),
        "candidates": candidates,
    }))


if __name__ == "__main__":
    main()
