#!/usr/bin/env python3
"""Tests for vi-evaluate.py strategy_spec extensions — regime gate and
product (interaction) terms (skill-gym expressiveness slice)."""
import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location(
    "vi_evaluate", ROOT / "scripts" / "trading" / "vi" / "vi-evaluate.py")
vie = importlib.util.module_from_spec(spec)
sys.modules["vi_evaluate"] = vie
spec.loader.exec_module(vie)


def _rows():
    """Two dates x four syms; quality high on a/b, momentum rising."""
    rows = []
    for date, mom in (("2024-06-30", -0.1), ("2024-09-30", 0.2)):
        for i, sym in enumerate(("A", "B", "C", "D")):
            rows.append({
                "sym": sym, "date": date,
                "qual": float(4 - i),          # A best .. D worst
                "mom_6_1": mom + i * 0.01,
                "pe": float(i + 1),
            })
    return rows


def test_regime_gate_filters_dates():
    rows = _rows()
    spec_d = {"kind": "price", "signal": "mom_6_1", "direction": +1,
              "regime": {"field": "mom_6_1", "agg": "median",
                         "op": "gt", "value": 0.0}}
    out = vie.compute_signals(rows, "t", spec_d)
    dates = {d for _, d in out}
    # 2024-06-30 median mom is negative -> gated out; 09-30 passes
    assert dates == {"2024-09-30"}, dates
    assert spec_d["_gate"]["dates_passed"] == 1


def test_regime_gate_fail_closed():
    rows = _rows()
    spec_d = {"kind": "price", "signal": "mom_6_1", "direction": +1,
              "regime": {"field": "nonexistent_field", "op": "gt",
                         "value": 0}}
    out = vie.compute_signals(rows, "t", spec_d)
    assert out == {}


def test_products_rank_combo_flat():
    rows = _rows()
    spec_d = {"kind": "rank_combo", "mode": "flat",
              "metrics": {"qual": [1, +1]},
              "products": [{"a": "qual", "b": "mom_6_1",
                            "weight": 1.0}]}
    out = vie.compute_signals(rows, "t", spec_d)
    # every sym/date gets a signal in (0,1]; the product term rewards
    # joint-high ranks — B/C (mid qual x mid-high mom) outscore A
    # (top qual but worst mom) on the combined signal
    assert len(out) == 8
    d = "2024-09-30"
    vals = {s: v for (s, dd), v in out.items() if dd == d}
    assert all(0 < v <= 1 for v in vals.values())
    assert max(vals, key=vals.get) == "B"


def test_products_agree_combine():
    rows = _rows()
    spec_d = {"kind": "rank_combo", "mode": "flat", "metrics": {},
              "products": [{"a": "qual", "b": "pe", "weight": 1.0,
                            "dir_a": +1, "dir_b": -1,
                            "combine": "agree"}]}
    out = vie.compute_signals(rows, "t", spec_d)
    assert len(out) == 8


def test_validate_skill_rejects_bad_products():
    doc = {"id": "x", "version": 1, "author_agent": "t",
           "parent_card": "c", "evidence_pointer": "e",
           "provenance": {},
           "strategy_spec": {"kind": "price", "signal": "mom_6_1",
                             "products": [{"a": "x"}]}}
    errs = vie._validate_skill(doc, Path("skills/x.yml"))
    assert any("products" in e for e in errs)


def test_validate_skill_accepts_regime_and_products():
    doc = {"id": "x", "version": 1, "author_agent": "t",
           "parent_card": "c", "evidence_pointer": "e",
           "provenance": {},
           "strategy_spec": {"kind": "rank_combo", "mode": "flat",
                             "metrics": {"qual": [1, 1]},
                             "products": [{"a": "qual", "b": "pe",
                                           "weight": 0.5}],
                             "regime": {"field": "mom_6_1",
                                        "op": "gt", "value": 0}}}
    assert vie._validate_skill(doc, Path("skills/x.yml")) == []


if __name__ == "__main__":
    for name, fn in sorted(list(globals().items())):
        if name.startswith("test_"):
            fn()
            print(f"PASS {name}")
