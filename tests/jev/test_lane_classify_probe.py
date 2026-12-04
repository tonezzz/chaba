"""Offline tests for scripts/jev/lane-classify-probe.py — no network.

The probe's value is that it mirrors classify_lane exactly; these tests
pin the post-processing (_effective_lane), the per-case wrapper
(probe_case) and the summary splits, plus a corpus sanity check so a
bad rebuild can't ship an unlabeled/lane-invalid benchmark.
"""
import importlib.util
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "scripts" / "board"))

SPEC = importlib.util.spec_from_file_location(
    "lane_classify_probe",
    REPO / "scripts" / "jev" / "lane-classify-probe.py")
probe = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(probe)

import dispatch_repos as dr  # noqa: E402


def test_effective_lane_conf_floor():
    lane, src, conf = probe._effective_lane(
        {"choice": "free_lane", "confidence": 0.3}, 0.5)
    assert (lane, src) == ("devin", "fallback")


def test_effective_lane_invalid_choice():
    lane, src, _ = probe._effective_lane(
        {"choice": "jules", "confidence": 0.9}, 0.5)
    assert (lane, src) == ("devin", "jevos")


def test_effective_lane_valid():
    lane, src, conf = probe._effective_lane(
        {"choice": "paid_frontier", "confidence": 0.8}, 0.5)
    assert (lane, src, conf) == ("paid_frontier", "jevos", 0.8)


def test_probe_case_correct_and_error(monkeypatch):
    case = {"id": "c1", "title": "t", "brief": "b",
            "expected": "devin", "label_source": "explicit"}
    monkeypatch.setattr(dr, "jevos_lane",
                        lambda state, base=None, timeout=30:
                        {"choice": "devin", "confidence": 0.9})
    r = probe.probe_case(case, "http://x", 0.5, 5)
    assert r["correct"] and r["source"] == "jevos"

    def boom(state, base=None, timeout=30):
        raise OSError("down")
    monkeypatch.setattr(dr, "jevos_lane", boom)
    r = probe.probe_case(case, "http://x", 0.5, 5)
    assert not r["correct"] and r["source"] == "error"


def test_summarize_splits_label_sources():
    rows = [
        {"id": "a", "expected": "devin", "label_source": "explicit",
         "predicted": "devin", "source": "jevos", "conf": 0.9,
         "correct": True, "ms": 10},
        {"id": "b", "expected": "free_lane", "label_source": "rule",
         "predicted": "devin", "source": "fallback", "conf": 0.2,
         "correct": False, "ms": 20},
        {"id": "c", "expected": "devin", "label_source": "jevos-baseline",
         "predicted": "devin", "source": "jevos", "conf": 0.7,
         "correct": True, "ms": 30},
        {"id": "d", "expected": "manual", "label_source": "explicit",
         "predicted": None, "source": "error", "conf": 0.0,
         "correct": False, "ms": 5},
    ]
    s = probe.summarize(rows, "http://x")
    assert s["n"] == 4 and s["errors"] == 1
    # accuracy excludes the error row: 2/3 correct
    assert s["acc"] == 0.6667
    assert s["acc_independent"] == 0.5   # explicit 1/2 (error excluded)
    assert s["acc_jevos_baseline"] == 1.0
    assert s["fallbacks"] == 1
    # error rows must not appear as baseline flips
    assert s["baseline_flips"] == 0


def test_corpus_rows_are_labeled_and_lane_valid():
    cases = probe.DEFAULT_CASES
    assert cases.exists(), f"missing corpus: {cases}"
    valid = {"codemod", "free_lane", "paid_frontier", "devin", "manual"}
    sources = {"explicit", "rule", "jevos-baseline"}
    n = 0
    for line in cases.read_text().splitlines():
        if not line.strip():
            continue
        r = json.loads(line)
        assert r["expected"] in valid, r
        assert r["label_source"] in sources, r
        assert r["id"] and r["title"] is not None, r
        n += 1
    assert n >= 30, f"corpus too small: {n}"
