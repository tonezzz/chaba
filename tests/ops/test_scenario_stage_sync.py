"""Tests for stacks/services/ada-scenario-runner/stage-sync.sh
(card ada-scenario-runner-staged-drift-auto-stage, OPS-2067).

stage-sync.sh is the single payload manifest for the
~/.local/share/ada-scenario-runner staged copies: install.sh stages
through it (--force), git-safe-pull.sh's tail hook runs its guarded
auto mode every repo-sync tick, and scenario-runner-drift-check.py
watches the same files. These tests pin the contract:

* every payload source exists in the repo and maps to its staged name
* the drift-check PAYLOAD manifest covers exactly the same sources
* git-safe-pull.sh actually invokes the hook (a deleted call line would
  silently return the fleet to manual-install drift)
* auto mode stages into a fake HOME only from the canonical checkout
  (~/CascadeProjects/chaba), skips dirty/syntax-broken sources, honors
  the stage-sync.disabled hold, and never fails the pull (exit 0)

Functional cases build a throwaway git checkout at the canonical path
under a fake HOME — real git, real install, no systemd/network.
"""
from __future__ import annotations

import importlib.util
import os
import re
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
STACK = REPO / "stacks" / "services" / "ada-scenario-runner"
SCRIPT = STACK / "stage-sync.sh"
INSTALL = STACK / "install.sh"
GIT_SAFE_PULL = REPO / "scripts" / "git-safe-pull.sh"
DRIFT_CHECK = REPO / "scripts" / "ops" / "scenario-runner-drift-check.py"

PAYLOAD_RE = re.compile(r'^\s*"([^"]+\|[^"]+\|[^"]*)"')


def payload_entries() -> list[tuple[str, str, str]]:
    """(src-rel, staged-name, optional-flag) from stage-sync.sh PAYLOAD."""
    out = []
    for line in SCRIPT.read_text().splitlines():
        m = PAYLOAD_RE.match(line)
        if m:
            rel, name, opt = m.group(1).split("|")
            out.append((rel, name, opt))
    return out


def drift_check_payload() -> set[str]:
    spec = importlib.util.spec_from_file_location(
        "scenario_runner_drift_check", DRIFT_CHECK)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return {repo_rel for _, repo_rel in mod.PAYLOAD}


class TestPayloadManifest:
    def test_payload_parsed(self):
        entries = payload_entries()
        assert len(entries) >= 3, "PAYLOAD manifest parse drifted"

    def test_every_source_exists_and_names_match(self):
        for rel, name, _opt in payload_entries():
            src = REPO / rel
            assert src.is_file(), f"payload source missing: {rel}"
            assert name == src.name, (
                f"{rel} stages as {name!r} — staged name must be the "
                "basename or consumers break")

    def test_drift_check_covers_same_sources(self):
        staged = {rel for rel, _n, _o in payload_entries()}
        watched = drift_check_payload()
        assert staged == watched, (
            "stage-sync.sh PAYLOAD and scenario-runner-drift-check.py "
            f"PAYLOAD diverged — staged-only={staged - watched} "
            f"watched-only={watched - staged}")

    def test_git_safe_pull_invokes_hook(self):
        text = GIT_SAFE_PULL.read_text()
        assert "stage-sync.sh" in text, (
            "git-safe-pull.sh lost the stage-sync tail hook — staged "
            "copies drift back to manual install.sh")

    def test_install_delegates_and_has_stage_only(self):
        text = INSTALL.read_text()
        assert "--stage-only" in text
        assert 'stage-sync.sh" --force' in text, (
            "install.sh must stage through stage-sync.sh --force so "
            "the payload manifest stays single-sourced")


# ---------------- functional auto-mode tests ----------------

PAYLOAD_SRCS = [
    "stacks/services/ada-scenario-runner/scenario-suite-run.sh",
    "scripts/ada/scenario-provider-gate.py",
    "scripts/ada/chaba_event.py",
]


def _git(repo: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-C", str(repo), *args], check=True,
        env={**os.environ,
             "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t",
             "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"},
        capture_output=True)


def _seed_repo(repo: Path) -> None:
    for rel in PAYLOAD_SRCS:
        dst = repo / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes((REPO / rel).read_bytes())
    _git(repo, "init", "-q")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "seed")


@pytest.fixture()
def fake_home(tmp_path: Path) -> tuple[Path, Path]:
    """(home, repo) — repo is a git checkout at the canonical path
    ~/CascadeProjects/chaba under a fake HOME, seeded with the real
    payload sources committed clean; the staged dir is provisioned."""
    home = tmp_path.resolve() / "home"
    repo = home / "CascadeProjects" / "chaba"
    staged = home / ".local" / "share" / "ada-scenario-runner"
    staged.mkdir(parents=True)
    _seed_repo(repo)
    return home, repo


def _run(home: Path, repo: Path, *extra: str) -> subprocess.CompletedProcess:
    env = {**os.environ, "HOME": str(home)}
    return subprocess.run(
        ["bash", str(SCRIPT), str(repo), *extra],
        env=env, capture_output=True, text=True, timeout=60)


def _staged(home: Path, name: str) -> Path:
    return home / ".local" / "share" / "ada-scenario-runner" / name


def test_auto_mode_restages_drifted_copy(fake_home):
    home, repo = fake_home
    gate = _staged(home, "scenario-provider-gate.py")
    gate.write_text("# stale staged copy\n")
    os.utime(gate, (1, 1))  # ancient mtime — must not block repo-wins

    r = _run(home, repo)
    assert r.returncode == 0, r.stderr
    assert gate.read_bytes() == (
        repo / "scripts/ada/scenario-provider-gate.py").read_bytes()
    assert "restaged" in r.stdout


def test_auto_mode_idempotent_when_clean(fake_home):
    home, repo = fake_home
    first = _run(home, repo)
    assert first.returncode == 0
    second = _run(home, repo)
    assert second.returncode == 0
    assert "restaged" not in second.stdout
    assert "installed" not in second.stdout


def test_auto_mode_skips_dirty_source(fake_home):
    home, repo = fake_home
    rel = "scripts/ada/scenario-provider-gate.py"
    (repo / rel).write_text("# uncommitted local edit\n")

    r = _run(home, repo)
    assert r.returncode == 0, r.stderr
    assert "dirty" in r.stderr
    # the dirty source must NOT reach the staged copy (absent or clean)
    staged_gate = _staged(home, "scenario-provider-gate.py")
    if staged_gate.exists():
        assert staged_gate.read_text() != "# uncommitted local edit\n"
    # sibling clean files still staged
    assert _staged(home, "scenario-suite-run.sh").is_file()


def test_auto_mode_skips_syntax_broken_source(fake_home):
    home, repo = fake_home
    rel = "scripts/ada/chaba_event.py"
    (repo / rel).write_text("def broken(:\n")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "break it")

    r = _run(home, repo)
    assert r.returncode == 0, r.stderr
    assert "syntax" in r.stderr


def test_auto_mode_disabled_sentinel_holds(fake_home):
    home, repo = fake_home
    staged_dir = home / ".local" / "share" / "ada-scenario-runner"
    (staged_dir / "stage-sync.disabled").write_text("hold\n")

    r = _run(home, repo)
    assert r.returncode == 0
    assert "disabled" in r.stdout
    assert not _staged(home, "scenario-suite-run.sh").exists()


def test_auto_mode_noncanonical_repo_never_stages(tmp_path):
    """A checkout outside ~/CascadeProjects/chaba (served writer,
    dispatch worktree, foreign clone) must not feed ~/.local/share."""
    home = tmp_path.resolve() / "home2"
    staged = home / ".local" / "share" / "ada-scenario-runner"
    staged.mkdir(parents=True)
    other = tmp_path.resolve() / "elsewhere" / "chaba"
    _seed_repo(other)

    r = _run(home, other)
    assert r.returncode == 0
    assert list(staged.iterdir()) == []


def test_auto_mode_requires_provisioned_dir(tmp_path):
    """No ~/.local/share/ada-scenario-runner -> host not provisioned,
    auto mode must not bootstrap it."""
    home = tmp_path.resolve() / "home3"
    repo = home / "CascadeProjects" / "chaba"
    _seed_repo(repo)

    r = _run(home, repo)
    assert r.returncode == 0
    assert not (home / ".local" / "share" / "ada-scenario-runner").exists()


def test_force_mode_installs_unconditionally(tmp_path):
    home = tmp_path.resolve() / "home4"
    repo = home / "CascadeProjects" / "chaba"
    _seed_repo(repo)
    # dirty the tree — --force is the operator path, guards don't apply
    (repo / PAYLOAD_SRCS[0]).write_text("# operator edit\n")

    r = _run(home, repo, "--force")
    assert r.returncode == 0, r.stderr
    staged = home / ".local" / "share" / "ada-scenario-runner"
    for rel, name, _o in payload_entries():
        assert (staged / name).read_bytes() == (repo / rel).read_bytes()


def test_opt_out_env(fake_home):
    home, repo = fake_home
    env = {**os.environ, "HOME": str(home),
           "ADA_SCENARIO_STAGE_SYNC": "0"}
    r = subprocess.run(["bash", str(SCRIPT), str(repo)],
                       env=env, capture_output=True, text=True, timeout=60)
    assert r.returncode == 0
    assert not _staged(home, "scenario-suite-run.sh").exists()
