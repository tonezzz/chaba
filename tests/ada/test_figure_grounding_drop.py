"""Verification for the figure-grounding drop staged under
integrations/ada-voice/ (card
ada-grounding-gap-degraded-web-search-invented-gold-price / ADA-2912,
2026-12-22).

Session b3c1d4258b (2026-12-20): ada_market_quote kind=gold died
ok:false, the degraded duckduckgo web_search fallback returned a
NUMBERLESS snippet dump, and Ada spoke GTA buy 43,400 / sell 43,500 THB
— figures in no tool result, ~26% off the real fixing.

The drop fixes it three ways:
- web.py: the degraded auto-fallback returns ok:false 'live search
  unavailable' — the unverified duckduckgo payload is withheld under
  degraded_result (audit only, scrubbed from figure evidence), while
  explicit provider='duckduckgo' keeps ok:true hits carrying
  grounding=unverified_fallback + speech_rule (every lane);
- tool_guide.yml + DEFAULT_ADA_INSTRUCTIONS + the web_search tool
  schema: the no-invented-figures / unavailable contract in the
  model-facing docs;
- realtime_provider.py: _figure_grounding_problems — armed only on
  degraded/failed/untrusted live-data results — flags narration figures
  absent from the turn's tool evidence and forces an out-loud re-voice
  correction (same channel as the phantom-claim gate); deep-research
  rounds treat the ok:false envelope as a failed round;
- tool_runner/common.py: _storm_error_class exempts the withheld
  degraded_result envelope from storm-breaker accounting (keyed on
  degraded_result, not the generic degraded flag — memory-search
  timeouts still count).

Logic coverage lives ada-voice-side in tests/test_ungrounded_figures.py
+ tests/scenarios/web_search_degraded.yaml (staged copies here) — this
suite guards the staged artifacts and the patches' applyability.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from tests.ada._checkout import materialize_head, materialize_main
from tests.ada._drops import check_patch, drop_guard_ok

REPO = Path(__file__).resolve().parents[2]
DROP = REPO / "integrations" / "ada-voice"
PATCHES = [
    DROP / "backend" / "tool_runner.web.figure-grounding.patch",
    DROP / "backend" / "tool_runner.common.figure-grounding.patch",
    DROP / "backend" / "tool_guide.figure-grounding.patch",
    DROP / "backend" / "realtime_provider.figure-grounding.patch",
    DROP / "tests" / "scenario_engine.figure-grounding.patch",
    DROP / "tests" / "test_web_search.figure-grounding.patch",
]
UNIT_TEST = DROP / "tests" / "test_ungrounded_figures.py"
SCENARIO = DROP / "tests" / "scenarios" / "web_search_degraded.yaml"
README = DROP / "README.md"
JOB = (REPO / "docs" / "ssot" / "jobs" / "voice"
       / "2026-12-22-ada-grounding-figure-guard.yml")

ADA_PI = Path.home() / "CascadeProjects" / "ada-voice"


def test_all_patches_present():
    for p in PATCHES:
        assert p.exists(), f"missing {p}"


def test_web_patch_carries_the_result_contract():
    text = PATCHES[0].read_text()
    assert "a/backend/tool_runner/web.py" in text
    for marker in ("_WEB_UNVERIFIED_SPEECH_RULE",
                   '"grounding"', '"speech_rule"',
                   '"unverified_fallback"',
                   'provider_used"] == "duckduckgo"',
                   '"ok": False', "live search unavailable",
                   '"degraded_result"'):
        assert marker in text, f"web.py marker {marker!r} missing"


def test_common_patch_exempts_withheld_envelope_from_storm():
    text = PATCHES[1].read_text()
    assert "a/backend/tool_runner/common.py" in text
    for marker in ("_storm_error_class", "degraded_result",
                   "return None"):
        assert marker in text, f"common marker {marker!r} missing"


def test_guide_patch_carries_the_rule():
    text = PATCHES[2].read_text()
    assert "a/backend/tool_guide.yml" in text
    for marker in ("provider_used='duckduckgo'", "speech_rule",
                   "couldn't verify"):
        assert marker in text, f"tool_guide marker {marker!r} missing"


def test_provider_patch_carries_guard_and_revoice():
    text = PATCHES[3].read_text()
    assert "a/backend/realtime_provider.py" in text
    for marker in ("_figure_grounding_problems", "_figure_tokens",
                   "_figure_guard_armed", "_FIGURE_DATA_TOOLS",
                   "_send_figure_correction", "_figure_user_context",
                   '"ungrounded_figures"', "LIVE-FIGURE CLAIMS"):
        assert marker in text, f"provider marker {marker!r} missing"


def test_scenario_engine_patch_adds_web_search_stub():
    text = PATCHES[4].read_text()
    assert "a/tests/scenario_engine.py" in text
    for marker in ("_fake_ws_gemini", "_fake_ws_ddg",
                   "_web_search_gemini", "_web_search_ddg"):
        assert marker in text, f"engine marker {marker!r} missing"


def test_web_search_test_patch_tracks_new_contract():
    text = PATCHES[5].read_text()
    assert "a/tests/test_web_search.py" in text
    for marker in ('"degraded_result"', "live search unavailable",
                   '"ok"'):
        assert marker in text, f"test_web_search marker {marker!r} missing"


def test_unit_test_file_staged_and_compiles():
    assert UNIT_TEST.exists()
    proc = subprocess.run(
        [sys.executable, "-m", "py_compile", str(UNIT_TEST)],
        capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr[-400:]
    body = UNIT_TEST.read_text()
    for marker in ("_figure_grounding_problems", "INCIDENT_CLAIM",
                   "test_invented_figures_flagged_on_degraded_turn",
                   "test_degraded_search_invented_figures_revoces",
                   "43,400", "43,500"):
        assert marker in body, f"unit-test marker {marker!r} missing"


def test_scenario_file_staged_with_degraded_fixture():
    assert SCENARIO.exists()
    body = SCENARIO.read_text()
    for marker in ("web_search:", "gemini:", "duckduckgo:",
                   "error:", "grounding", "unverified_fallback",
                   "web_search_degraded"):
        assert marker in body, f"scenario marker {marker!r} missing"


def test_readme_lists_the_drop():
    text = README.read_text()
    assert "Drop 31" in text and "figure-grounding" in text


def test_job_record_exists():
    assert JOB.exists()


@pytest.mark.skipif(not (ADA_PI / ".git").exists(),
                    reason="no ada-voice checkout reachable")
def test_patches_apply_vs_upstream_main(tmp_path):
    dst = tmp_path / "ada-voice"
    materialize_main(dst, ADA_PI)
    states = [check_patch(p, dst) for p in PATCHES]
    for p, s in zip(PATCHES, states):
        assert drop_guard_ok([s]), f"{p.name} state {s} vs ada-voice"


@pytest.mark.skipif(not (ADA_PI / ".git").exists(),
                    reason="no ada-voice checkout reachable")
def test_patch_state_vs_checkout(tmp_path):
    dst = tmp_path / "ada-voice"
    materialize_head(dst, ADA_PI)
    states = [check_patch(p, dst) for p in PATCHES]
    for p, s in zip(PATCHES, states):
        assert drop_guard_ok([s]), f"{p.name} state {s} vs checkout"
