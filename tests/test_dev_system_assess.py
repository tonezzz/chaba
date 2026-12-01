import importlib.util
import json
from pathlib import Path


SCRIPT = Path(__file__).resolve().parents[1] / "scripts/dev-system-assess.py"
SPEC = importlib.util.spec_from_file_location("dev_system_assess", SCRIPT)
ASSESS = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(ASSESS)


def _patch_repo(monkeypatch, tmp_path, linked=False):
    ssot = tmp_path / "docs/ssot/ssot.dev-system.assessment.yml"
    ssot.parent.mkdir(parents=True)
    ssot.write_text("score:\n  branches_total: 0\n", encoding="utf-8")
    reports = tmp_path / "reports"

    monkeypatch.setattr(ASSESS, "REPO", tmp_path)
    monkeypatch.setattr(ASSESS, "SSOT", ssot)
    monkeypatch.setattr(ASSESS, "REPORTS_DIR", reports)
    monkeypatch.setattr(ASSESS, "count_branches", lambda: 3)
    monkeypatch.setattr(
        ASSESS,
        "branches_ahead_of_master",
        lambda: [{"branch": "dispatch/test", "commits_ahead": 1}],
    )
    monkeypatch.setattr(ASSESS, "count_worktrees", lambda: 2)
    monkeypatch.setattr(ASSESS, "count_untracked", lambda: 0)
    monkeypatch.setattr(ASSESS, "count_active_foci", lambda: 1)
    monkeypatch.setattr(ASSESS, "load_report_json", lambda name: {})
    monkeypatch.setattr(ASSESS, "is_linked_worktree", lambda: linked)
    return ssot, reports


def test_metrics_only_never_writes_ssot(monkeypatch, tmp_path):
    ssot, reports = _patch_repo(monkeypatch, tmp_path)
    before = ssot.read_text(encoding="utf-8")

    assessment = ASSESS.build_assessment(check_only=False, metrics_only=True)

    assert ssot.read_text(encoding="utf-8") == before
    assert assessment["score"]["branches_total"] == 3
    assert json.loads((reports / "DEV_SYSTEM_ASSESSMENT.json").read_text())["score"]["worktrees_total"] == 2
    assert (reports / "DEV_SYSTEM_ASSESSMENT.md").exists()


def test_bare_run_in_linked_worktree_skips_ssot(monkeypatch, tmp_path, capsys):
    ssot, reports = _patch_repo(monkeypatch, tmp_path, linked=True)
    before = ssot.read_text(encoding="utf-8")

    ASSESS.build_assessment(check_only=False, metrics_only=False)

    assert ssot.read_text(encoding="utf-8") == before
    assert (reports / "DEV_SYSTEM_ASSESSMENT.json").exists()
    assert "skipping SSOT write inside a linked worktree" in capsys.readouterr().err


def test_bare_run_in_main_checkout_writes_ssot(monkeypatch, tmp_path):
    ssot, reports = _patch_repo(monkeypatch, tmp_path, linked=False)

    ASSESS.build_assessment(check_only=False, metrics_only=False)

    assert "last_reviewed" in ssot.read_text(encoding="utf-8")
    assert (reports / "DEV_SYSTEM_ASSESSMENT.json").exists()
