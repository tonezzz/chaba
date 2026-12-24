"""set_anomaly_scan R1 sector-momfit-cluster distinct-symbol gate
(card set-anomaly-scan-r1-distinct-symbols / OPS-3265).

Regression: R1 counted gainer-ENTRIES per sector over the trailing
7d window, so one momentum runner re-qualifying in the top-25 on
consecutive runs satisfied n>=3 and filed a sector card — SOLAR in
CONS on 2026-12-22/23/24 (+3.1%/+9.4%/+11.4%) fired
set-anomaly-sector-cons with "3 momentum-fit gainers across 3 runs"
although all three entries were the same stock (THRE/INSUR showed the
same shape). eval_anomalies() now also requires >=2 distinct symbols
per sector.

Synthetic coverage only — no repo data, no network, no board-api:

* single-name 3-run cluster does NOT trigger R1 (the bug)
* 2-name / 3-run cluster still triggers R1
* boundary guards: <3 entries, single run date, mom6<=0, UNKNOWN
"""

from __future__ import annotations

import importlib.util
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SCRIPT = (REPO / "experiments" / "gold-thb-usd-causality" / "live" /
          "set_anomaly_scan.py")

spec = importlib.util.spec_from_file_location("set_anomaly_scan", SCRIPT)
sas = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sas)

ASOF = "2026-12-24"          # cutoff = 2026-12-17 (7d window)


def gainer(symbol, sector="CONS", mom6=10.0):
    return {"symbol": symbol, "sector": sector,
            "stock_mom6m_pct": mom6}


def run(date, gainers):
    # empty phenotype_counts -> R2/R3 dominance rules stay silent
    return {"date": date, "gainers": gainers, "phenotype_counts": {}}


def r1_slugs(trig):
    return [t["slug"] for t in trig
            if t["kind"] == "sector-momfit-cluster"]


class TestR1DistinctSymbols(unittest.TestCase):

    def test_single_name_three_runs_does_not_fire(self):
        # the SOLAR/CONS shape: same stock, mom6>0, top-25 three runs
        state = {"runs": [
            run("2026-12-22", [gainer("SOLAR")]),
            run("2026-12-23", [gainer("SOLAR")]),
        ]}
        cur = run("2026-12-24", [gainer("SOLAR")])
        self.assertNotIn("sector-cons", r1_slugs(sas.eval_anomalies(
            cur, state, ASOF)))

    def test_single_name_many_entries_does_not_fire(self):
        # even 4 repeats of one name across 4 runs is not a cluster
        state = {"runs": [
            run("2026-12-21", [gainer("THRE", sector="INSUR")]),
            run("2026-12-22", [gainer("THRE", sector="INSUR")]),
            run("2026-12-23", [gainer("THRE", sector="INSUR")]),
        ]}
        cur = run("2026-12-24", [gainer("THRE", sector="INSUR")])
        self.assertNotIn("sector-insur",
                         r1_slugs(sas.eval_anomalies(cur, state, ASOF)))

    def test_two_names_three_runs_still_fires(self):
        # AAA on d22+d24, BBB on d23 -> 3 entries, 2 names, 3 dates
        state = {"runs": [
            run("2026-12-22", [gainer("AAA")]),
            run("2026-12-23", [gainer("BBB")]),
        ]}
        cur = run("2026-12-24", [gainer("AAA")])
        trig = sas.eval_anomalies(cur, state, ASOF)
        self.assertIn("sector-cons", r1_slugs(trig))
        ev = next(t["evidence"] for t in trig
                  if t["slug"] == "sector-cons")
        self.assertIn("2 distinct symbols", ev)

    def test_two_names_one_entry_each_does_not_fire(self):
        # breadth without volume: 2 entries < CLUSTER_MIN_GAINERS
        state = {"runs": [run("2026-12-23", [gainer("AAA")])]}
        cur = run("2026-12-24", [gainer("BBB")])
        self.assertNotIn("sector-cons", r1_slugs(sas.eval_anomalies(
            cur, state, ASOF)))

    def test_single_day_burst_does_not_fire(self):
        # 3 names but all on one run date -> <2 distinct dates
        cur = run("2026-12-24",
                  [gainer("AAA"), gainer("BBB"), gainer("CCC")])
        self.assertNotIn("sector-cons", r1_slugs(sas.eval_anomalies(
            cur, {"runs": []}, ASOF)))

    def test_mom6_nonpositive_does_not_count(self):
        # dead-cat pops (mom6<=0) are not momentum-fit gainers
        state = {"runs": [
            run("2026-12-22", [gainer("AAA", mom6=-4.0)]),
            run("2026-12-23", [gainer("BBB", mom6=0.0)]),
        ]}
        cur = run("2026-12-24", [gainer("CCC", mom6=-1.0)])
        self.assertNotIn("sector-cons", r1_slugs(sas.eval_anomalies(
            cur, state, ASOF)))

    def test_unknown_sector_excluded(self):
        state = {"runs": [
            run("2026-12-22", [gainer("AAA", sector="UNKNOWN")]),
            run("2026-12-23", [gainer("BBB", sector="UNKNOWN")]),
        ]}
        cur = run("2026-12-24", [gainer("CCC", sector="UNKNOWN")])
        self.assertEqual([], r1_slugs(sas.eval_anomalies(
            cur, state, ASOF)))

    def test_window_excludes_stale_runs(self):
        # names outside the 7d window don't count toward the cluster
        state = {"runs": [
            run("2026-12-10", [gainer("AAA")]),   # before cutoff 12-17
            run("2026-12-23", [gainer("BBB")]),
        ]}
        cur = run("2026-12-24", [gainer("CCC")])
        # only BBB+CCC in-window = 2 entries < 3 -> no fire
        self.assertNotIn("sector-cons", r1_slugs(sas.eval_anomalies(
            cur, state, ASOF)))


if __name__ == "__main__":
    unittest.main()
