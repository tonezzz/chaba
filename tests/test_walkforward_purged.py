"""walkforward_purged — purged/embargoed walk-forward harness.

Synthetic coverage only — no repo data, no network, no pandas.
Proves the gate-4 invariant: no training label interval can reach the
test window (purge gap >= max label horizon), embargo zones are carved
out of later folds' train sets, and the emitted block satisfies the
TRL stage-5 metrics.walk_forward path.
"""

from __future__ import annotations

import importlib.util
import json
import sys
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SCRIPT = (REPO / "experiments" / "trading-strategy-eval"
          / "walkforward_purged.py")

spec = importlib.util.spec_from_file_location("walkforward_purged",
                                              SCRIPT)
wf = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = wf  # dataclass annotation resolution needs this
spec.loader.exec_module(wf)


def weekdays(d0, d1):
    out = []
    d = d0
    while d <= d1:
        if d.weekday() < 5:
            out.append(d)
        d += timedelta(days=1)
    return out


CAL = weekdays(date(2014, 1, 1), date(2026, 6, 30))
POS = {d: i for i, d in enumerate(CAL)}


def select_k2(fold):
    return {"k": 2}


def run_test_k(params, fold):
    return {"total_ret_pct": float(params["k"]),
            "sharpe": 0.5 * params["k"],
            "n_days": len(fold.test_dates())}


def run_basic(**kw):
    args = dict(dates=CAL, train_span=1260, test_span=252, step=252,
                purge=126, embargo=5, label_horizon=126,
                eval_start="2021-01-01", eval_end="2025-12-31",
                select_params=select_k2, run_test=run_test_k,
                label="test-study")
    args.update(kw)
    return wf.run_walk_forward(**args)


class TestLabelOverlap(unittest.TestCase):
    """The card's core requirement: purge gap >= max label horizon."""

    def _assert_no_overlap(self, res, horizon_obs):
        for f in res.folds:
            ts_pos = POS[f.test_start]
            for lo, hi in f.train_intervals:
                # every train date's label spans horizon_obs forward;
                # the binding constraint is the interval's last date
                self.assertLess(POS[hi] + horizon_obs, ts_pos,
                                f"fold {f.fold}: train label from "
                                f"{hi} reaches test start {f.test_start}")

    def test_obs_units_no_overlap(self):
        res = run_basic()
        self.assertGreater(res.block()["n_folds"], 0)
        self._assert_no_overlap(res, 126)

    def test_cal_units_no_overlap(self):
        res = run_basic(train_span=timedelta(days=5 * 365),
                        test_span=timedelta(days=365),
                        step=timedelta(days=365),
                        purge=timedelta(days=200),
                        embargo=timedelta(days=10),
                        label_horizon=timedelta(days=180))
        self.assertGreater(res.block()["n_folds"], 0)
        for f in res.folds:
            for lo, hi in f.train_intervals:
                # label ends hi + 180d; must be strictly before test
                self.assertLess(hi + timedelta(days=180),
                                f.test_start,
                                f"fold {f.fold}: label overlap")

    def test_purge_violation_raises(self):
        with self.assertRaises(wf.PurgeViolation):
            run_basic(purge=60, embargo=0, label_horizon=126)

    def test_mixed_units_still_verified(self):
        # obs purge, cal horizon — config check can't compare units,
        # per-fold verification must still catch insufficiency
        with self.assertRaises(wf.PurgeViolation):
            run_basic(purge=10, embargo=0,
                      label_horizon=timedelta(days=400))

    def test_unverified_purge_warns(self):
        res = run_basic(label_horizon=None,
                        purge=0, embargo=0)
        self.assertTrue(any("UNVERIFIED" in w
                            for w in res.warnings))


class TestEmbargo(unittest.TestCase):
    def test_post_test_zones_carved(self):
        # tiny horizon so a large embargo is legal; zones after each
        # prior test end must be absent from later train intervals
        res = run_basic(purge=10, embargo=30, label_horizon=5)
        zones = []
        for j, f in enumerate(res.folds[:-1]):
            # embargo zone = 30 obs after f.test_end
            end_pos = POS[f.test_end]
            zone = set(CAL[end_pos + 1:end_pos + 31])
            zones.append(zone)
        for f in res.folds[1:]:
            train = set()
            for lo, hi in f.train_intervals:
                train.update(d for d in CAL
                             if lo <= d <= hi)
            for zone in zones:
                # only zones that fall inside this fold's train
                # bounding window can bite
                self.assertFalse(train & zone,
                                 f"fold {f.fold}: embargo zone leaked "
                                 "into train set")

    def test_embargo_extends_pre_test_gap(self):
        res = run_basic(purge=126, embargo=21, label_horizon=126)
        f = res.folds[0]
        # last train date must sit purge+embargo obs before test start
        gap = POS[f.test_start] - POS[f.train_window[1]] - 1
        self.assertGreaterEqual(gap, 126 + 21 - 1)


class TestFoldGeometry(unittest.TestCase):
    def test_eval_anchor_and_count(self):
        res = run_basic()
        self.assertEqual(res.folds[0].test_start,
                         date(2021, 1, 1))
        # 2021..2025 inclusive = 5 yearly folds
        self.assertEqual(len(res.folds), 5)
        for f in res.folds:
            self.assertFalse(f.test_truncated)
            self.assertTrue(f.train_window[0] < f.train_window[1])

    def test_expanding_window(self):
        res = run_basic(train_span=None)
        f = res.folds[0]
        self.assertEqual(f.train_intervals[0][0], CAL[0])

    def test_overlapping_step(self):
        res = run_basic(step=126)  # semi-annual steps, 1y tests
        self.assertGreater(len(res.folds), 5)
        # test windows overlap: fold1.test_start < fold0.test_end
        self.assertLess(res.folds[1].test_start, res.folds[0].test_end)

    def test_truncated_tail_flag(self):
        res = run_basic(eval_end="2026-06-30")
        self.assertTrue(res.folds[-1].test_truncated)

    def test_eval_end_clips_partial_window(self):
        # eval_end mid-window -> that fold is dropped entirely
        res = run_basic(eval_end="2024-06-30")
        for f in res.folds:
            self.assertLessEqual(f.test_end, date(2024, 6, 30))

    def test_string_spans(self):
        res = run_basic(train_span="5y", test_span="1y", step="1y",
                        purge="126", embargo="5",
                        label_horizon="126")
        # cal "1y" steps drift ~1-2 days/yr vs obs spans; the last
        # fold can clip past eval_end — accept >=4 anchored folds
        self.assertGreaterEqual(len(res.folds), 4)
        self.assertEqual(res.folds[0].test_start, date(2021, 1, 1))


class TestCallbacksAndArtifacts(unittest.TestCase):
    def test_select_info_and_baseline(self):
        def sel(fold):
            # (params, aux) tuple form -> select_info captured
            return ({"k": fold.fold % 3}, {"train_note": "x"})
        res = run_basic(select_params=sel,
                        baseline_params={"k": 9})
        f = res.folds[0]
        self.assertEqual(f.params, {"k": 0})
        self.assertEqual(f.select_info, {"train_note": "x"})
        self.assertIsNotNone(f.baseline_test)
        self.assertIn("wf_vs_fixed", res.block())

    def test_stage5_metrics_and_check(self):
        res = run_basic()
        m = res.stage5_metrics()
        self.assertIn("walk_forward", m)
        ok, detail = wf.check_stage5_metrics(m)
        self.assertTrue(ok, detail)
        ok2, _ = wf.check_stage5_metrics({"other": {}})
        self.assertFalse(ok2)

    def test_param_selection_freq(self):
        def sel(fold):
            return {"k": fold.fold % 2}
        res = run_basic(select_params=sel)
        freq = res.block()["param_selection_freq"]
        self.assertEqual(sum(freq.values()), len(res.folds))

    def test_write_json_artifact(self):
        res = run_basic()
        with tempfile.TemporaryDirectory() as td:
            p = res.write_json(td, study="edge-exhaust",
                               as_of="2026-12-19")
            self.assertTrue(p.exists())
            self.assertIn("walkforward-edge-exhaust-20261219.json",
                          p.name)
            doc = json.loads(p.read_text())
            self.assertEqual(doc["schema_version"],
                             "walkforward-purged/v1")
            self.assertEqual(doc["walk_forward"]["n_folds"],
                             len(res.folds))
            # every fold dict is JSON-clean already
            json.dumps(res.to_dict())

    def test_aggregate_fn_hook(self):
        def agg(folds):
            return {"custom": sum(f.test["sharpe"] for f in folds)}
        res = run_basic(aggregate_fn=agg)
        self.assertEqual(res.block()["oos"]["custom"],
                         sum(0.5 * 2 for _ in res.folds))


if __name__ == "__main__":
    unittest.main()
