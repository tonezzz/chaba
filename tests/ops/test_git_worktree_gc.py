"""git-worktree-gc.sh coverage (card disk-remediate-worktree-actuator).

Exercises the three removal proofs against a throwaway origin+clone under
a fake $HOME (so ~/CascadeProjects/dispatch-wt-* discovery works):

  * merged fast-path — clean worktree whose HEAD is an ancestor of
    origin/<default> is removed regardless of age
  * pushed fast-path — clean dispatch-wt-* whose card reads done and
    whose HEAD sha is advertised by `git ls-remote origin` is removed
    (the squash-merge case: never an ancestor, but provably on origin)
  * WT_GC_SAFE_ONLY=1 — only the two proof paths remove; dirty and
    unmerged trees are always kept (the disk-remediate T2 contract)

All git ops stay inside tmp_path; no network (origin is a local bare
repo, so `git ls-remote origin` resolves offline).
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts" / "ops" / "git-worktree-gc.sh"


def git(cwd: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git", "-C", str(cwd), *args], capture_output=True, text=True)


def commit(repo: Path, path: str, content: str, msg: str) -> None:
    p = repo / path
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(content)
    git(repo, "add", path)
    r = git(repo, "-c", "user.name=t", "-c", "user.email=t@t",
            "commit", "-qm", msg)
    assert r.returncode == 0, r.stderr


@pytest.fixture()
def env(tmp_path):
    """origin.git + clone at $HOME/CascadeProjects/chaba + card dir."""
    home = tmp_path / "home"
    projects = home / "CascadeProjects"
    projects.mkdir(parents=True)
    origin = tmp_path / "origin.git"
    origin.mkdir()
    r = subprocess.run(["git", "init", "-q", "--bare", "-b", "master",
                        str(origin)], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr

    seed = tmp_path / "seed"
    subprocess.run(["git", "clone", "-q", str(origin), str(seed)],
                   check=True)
    commit(seed, "README", "x\n", "init")
    git(seed, "push", "-q", "origin", "master")

    repo = projects / "chaba"
    subprocess.run(["git", "clone", "-q", str(origin), str(repo)],
                   check=True)
    cards = repo / "docs" / "ssot" / "kanban" / "cards"
    cards.mkdir(parents=True)
    git(repo, "fetch", "-q", "origin")

    e = dict(os.environ)
    e.update({
        "HOME": str(home),
        "WT_SALVAGE": str(tmp_path / "salvage"),
        "WT_GC_REPOS": str(repo),
        "WT_GC_MERGED_FP": "1",
        "WT_GC_PUSHED_FP": "1",
        "WT_GC_SAFE_ONLY": "0",
        "DRY_RUN": "1",
    })
    return {"home": home, "projects": projects, "repo": repo,
            "origin": origin, "env": e, "tmp": tmp_path}


def run_gc(env, **overrides):
    e = dict(env["env"])
    e.update({k: str(v) for k, v in overrides.items()})
    return subprocess.run(["bash", str(SCRIPT)], capture_output=True,
                          text=True, env=e, cwd=str(env["tmp"]),
                          timeout=120)


def age_files(path: Path, days: int = 3) -> None:
    """Backdate every file under path so worktree_active's LIVE_HOURS
    guard sees an idle tree (git worktree add stamps current mtimes)."""
    old = 946684800  # 2000-01-01, comfortably past any LIVE_HOURS window
    for p in path.rglob("*"):
        if p.is_file() or p.is_symlink():
            os.utime(p, (old, old))


def add_worktree(env, name, branch, base="master"):
    wt = env["projects"] / name
    r = git(env["repo"], "worktree", "add", str(wt), "-b", branch, base)
    assert r.returncode == 0, r.stderr
    age_files(wt)
    return wt


def test_merged_clean_removed_regardless_of_age(env):
    wt = add_worktree(env, "dispatch-wt-t-merged", "dispatch/t-merged")
    r = run_gc(env)
    assert f"WOULD-RM merged-clean: {wt}" in r.stdout
    r = run_gc(env, DRY_RUN=0)
    assert f"REMOVED merged-clean: {wt}" in r.stdout
    assert not wt.exists()


def test_pushed_dispatch_card_done_removed(env):
    tid = "20990101-000000-pushed-card"
    card = env["repo"] / "docs/ssot/kanban/cards" / "pushed-card.yml"
    card.write_text(
        "id: pushed-card\ncolumn: done\n"
        "comms:\n- at: '2026-01-01 00:00'\n  from: chaba\n"
        f"  text: pushed dispatch/{tid} to origin\n")
    git(env["repo"], "add", "docs/ssot/kanban/cards/pushed-card.yml")
    git(env["repo"], "-c", "user.name=t", "-c", "user.email=t@t",
        "commit", "-qm", "card")
    git(env["repo"], "push", "-q", "origin", "master")
    git(env["repo"], "fetch", "-q", "origin")

    wt = add_worktree(env, f"dispatch-wt-{tid}", f"dispatch/{tid}")
    commit(wt, "work.txt", "unmerged work\n", "wip")  # NOT in master
    age_files(wt)  # commit() restamps mtimes — re-age for the live guard
    git(wt, "push", "-q", "origin", f"HEAD:refs/heads/dispatch/{tid}")
    git(env["repo"], "fetch", "-q", "origin")

    r = run_gc(env)
    assert f"WOULD-RM pushed-clean: {wt}" in r.stdout, r.stdout
    r = run_gc(env, DRY_RUN=0)
    assert f"REMOVED pushed-clean: {wt}" in r.stdout
    assert not wt.exists()


def test_dirty_merged_worktree_never_removed(env):
    wt = add_worktree(env, "dispatch-wt-t-dirty", "dispatch/t-dirty")
    (wt / "dirty.txt").write_text("uncommitted\n")
    # young tree: merged-dirty note, then retention age-gate keeps it —
    # dirty trees are only ever touched past retention via salvage
    r = run_gc(env, DRY_RUN=0)
    assert f"SKIP merged-dirty(1): {wt}" in r.stdout
    assert wt.exists()
    assert "REMOVED" not in r.stdout


def test_safe_only_keeps_unmerged_clean(env):
    wt = add_worktree(env, "session-wt-unmerged", "session/unmerged")
    commit(wt, "w.txt", "x\n", "unmerged commit")  # not on origin
    # retention 0 would reap it in normal mode; safe-only must not
    r = run_gc(env, DRY_RUN=0, WT_GC_SAFE_ONLY=1, WT_GC_RETAIN_DAYS=0)
    assert f"SKIP safe-only: {wt}" in r.stdout
    assert wt.exists()
    # sanity: without safe-only the same tree is reaped by retention
    r = run_gc(env, DRY_RUN=1, WT_GC_SAFE_ONLY=0, WT_GC_RETAIN_DAYS=0)
    assert f"WOULD-RM clean: {wt}" in r.stdout


def test_pushed_path_requires_card_settled(env):
    tid = "20990101-000000-unsettled"
    wt = add_worktree(env, f"dispatch-wt-{tid}", f"dispatch/{tid}")
    commit(wt, "w.txt", "x\n", "wip")
    git(wt, "push", "-q", "origin", f"HEAD:refs/heads/dispatch/{tid}")
    git(env["repo"], "fetch", "-q", "origin")
    # pushed but no card -> not a proof path; retention 0 reaps it as
    # plain clean (normal mode), safe-only keeps it
    r = run_gc(env, DRY_RUN=1, WT_GC_SAFE_ONLY=1, WT_GC_RETAIN_DAYS=0)
    assert f"SKIP safe-only: {wt}" in r.stdout
    assert "pushed-clean" not in r.stdout


def test_repo_discovery_via_dispatch_wt_dirs(env):
    """WT_GC_REPOS unset -> repos owning ~/CascadeProjects/dispatch-wt-*
    are found via --git-common-dir, incl. non-static repos."""
    repo2 = env["projects"] / "mddb-fork"
    subprocess.run(["git", "clone", "-q", str(env["origin"]),
                    str(repo2)], check=True)
    git(repo2, "fetch", "-q", "origin")
    wt = env["projects"] / "dispatch-wt-mddb1"
    r = git(repo2, "worktree", "add", str(wt), "-b", "dispatch/mddb1",
            "master")
    assert r.returncode == 0, r.stderr
    age_files(wt)
    r = run_gc(env, WT_GC_REPOS="")
    assert f"WOULD-RM merged-clean: {wt}" in r.stdout, r.stdout
