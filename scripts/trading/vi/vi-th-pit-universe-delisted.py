#!/usr/bin/env python3
"""vi-th-pit-universe-delisted.py — residual survivorship bound for the
VI-TH PIT book backtest (follow-on to edge-exhaust-vi-th-pit-book,
OPS-2568 / card edge-exhaust-pit-universe-delisted).

The PIT sim could only score names Yahoo still serves fundamentals
for. Candidates that later delisted (DTAC, MAKRO, INTUCH, ...) have
prices in set_pit_stocks but ZERO Yahoo timeseries -> they were
excluded from BOTH the book picks and the EW benchmark. This script
quantifies what that exclusion did, analytically, using the actual
price paths (raw siamchart closes, same convention as the book sim):

  * bench_all  — EW of ALL priced candidates per quarter (the honest
                 PIT bench; includes unscorable delisted names).
  * bench_excl — EW of candidates minus unscorable (proxy for the
                 reported scored bench; validated against the JSON).
  * book scenarios — the reported book picks are unchanged; we model
                 contamination by unscorable names at three pick-share
                 assumptions: expected (their candidate share), stress
                 (2x share, capped), worst (every unscorable
                 candidate picked — min(k, n_un) slots).

Unscorable set = union-of-candidates symbols whose Yahoo timeseries
cache contains zero datapoints (verified 2026-12-15: Yahoo serves
nothing for names delisted before ~mid-2026; recently-delisted 2026
names like TTCL/MILL/SAM/THRE still have data and were scored).

Usage:
    vi-th-pit-universe-delisted.py   # -> docs/reports/edge-exhaust/
                                     #    pit-universe-delisted-<date>.{json,md}
"""
from __future__ import annotations

import importlib.util
import json
import math
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[3]
REPORT = (ROOT / "docs" / "reports" / "edge-exhaust"
          / "vi-th-pit-book-2026-12-15.json")
OUT_DIR = ROOT / "docs" / "reports" / "edge-exhaust"
TS_DIR = ROOT / "data" / "vi-backtest" / "timeseries"


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


m = _load("vi_th_pit_book", ROOT / "scripts" / "trading" / "vi" / "vi-th-pit-book.py")


def unscorable_syms(union: set[str]) -> set[str]:
    """Candidates with a Yahoo ts cache holding zero datapoints."""
    out = set()
    for s in union:
        p = TS_DIR / f"{s}.BK.json"
        if not p.exists():
            out.add(s)
            continue
        try:
            d = json.loads(p.read_text())
        except (OSError, json.JSONDecodeError):
            out.add(s)
            continue
        if sum(len(v) for v in d.values()) <= 0:
            out.add(s)
    return out


def cumret(P: pd.DataFrame, sym: str, d0, d1) -> float | None:
    """Gross cumulative return d0->d1 from the ffill'd close frame
    (series end -> flat, the sim's freeze convention)."""
    if sym not in P.columns:
        return None
    a = P[sym].get(d0)
    b = P[sym].get(d1)
    if a is None or b is None or not np.isfinite(a) or not np.isfinite(b) \
            or a <= 0:
        return None
    return float(b / a - 1.0)


def main() -> int:
    rep = json.loads(REPORT.read_text())
    sims = rep["sims"]

    cj = json.loads((m.CACHE_DIR / "candidates.json").read_text())
    pit_cand = {k: set(v) for k, v in cj["pit"].items()}
    score_dates = rep["params"]["score_dates"]

    panel = m.load_pit_panel()
    cal_full = m.master_calendar(panel)
    cal = cal_full[cal_full >= pd.Timestamp("2022-01-01")]

    union = set()
    for v in pit_cand.values():
        union |= v
    union |= set().union(*[set(v) for v in cj["cur"].values()])
    union = {s for s in union if s not in m.INDEX_SYMS}
    P = m.price_frame(panel, cal, union)

    # entry date per score date (same convention as simulate())
    entry = {}
    for sd in score_dates:
        i = cal.searchsorted(pd.Timestamp(sd))
        if i < len(cal):
            entry[sd] = cal[i]
    entry_of = {v: k for k, v in entry.items()}   # entry date -> score date

    UNSC = unscorable_syms(union)
    print(f"unscorable candidates: {sorted(UNSC)}", flush=True)

    # last raw date per unscorable sym (delist date proxy)
    last_raw = {}
    for s in UNSC:
        df = panel.get(s)
        if df is not None and len(df):
            last_raw[s] = str(df.index.max().date())

    results = {"generated_at": datetime.now(timezone.utc).isoformat(),
               "unscorable": sorted(UNSC),
               "unscorable_last_raw": last_raw,
               "scorers": {}}

    for scorer in ("v1abs", "rank"):
        sim = sims[f"pit:{scorer}"]
        quarters = sim["quarters"]
        sels = sim["selections"]
        rows = []
        bench_all_nav = bench_excl_nav = 1.0
        book_exp_nav = book_stress_nav = book_worst_nav = 1.0
        book_rep_nav = bench_rep_nav = 1.0
        unsc_detail = []
        for q in quarters:
            d0 = pd.Timestamp(q["from"])
            d1 = pd.Timestamp(q["to"])
            sd = entry_of.get(d0)
            cand = pit_cand.get(sd, set()) if sd else set()
            roster, unsc, excl = [], [], []
            for s in cand:
                if s not in P.columns:
                    continue
                v = P[s].get(d0)
                if v is None or not np.isfinite(v) or v <= 0:
                    continue
                (unsc if s in UNSC else excl).append(s)
                roster.append(s)
            r_all = [cumret(P, s, d0, d1) for s in roster]
            r_all = [r for r in r_all if r is not None]
            r_ex = [cumret(P, s, d0, d1) for s in excl]
            r_ex = [r for r in r_ex if r is not None]
            r_un = [cumret(P, s, d0, d1) for s in unsc]
            r_un = [r for r in r_un if r is not None]
            b_all = float(np.mean(r_all)) if r_all else 0.0
            b_ex = float(np.mean(r_ex)) if r_ex else 0.0
            r_uns = float(np.mean(r_un)) if r_un else None
            n_un = len(unsc)
            f = n_un / len(roster) if roster else 0.0
            book_rep = q["book"]
            bench_rep = q["bench"]
            # book scenarios while unscorable candidates exist:
            #   expected — unscorable picks at their candidate share f
            #   stress   — 2x share, capped at the whole book
            #   worst    — every unscorable candidate picked
            #             (min(k, n_un) slots; true upper bound)
            sel = sels.get(q["from"]) or {}
            k = int(sel.get("n") or 0)
            if n_un and r_uns is not None:
                f_stress = min(1.0, 2 * f)
                share_worst = (min(k, n_un) / k) if k else 1.0
                b_exp = (1 - f) * book_rep + f * r_uns
                b_str = (1 - f_stress) * book_rep + f_stress * r_uns
                b_worst = ((1 - share_worst) * book_rep
                           + share_worst * r_uns)
            else:
                b_exp = b_str = b_worst = book_rep
            rows.append({
                "from": q["from"], "to": q["to"],
                "sd": sd, "n_cand": len(roster), "n_unsc": n_un,
                "unsc": sorted(unsc),
                "bench_all": b_all, "bench_excl": b_ex,
                "bench_rep": bench_rep, "r_unsc": r_uns,
                "book_rep": book_rep,
                "book_exp": b_exp, "book_stress": b_str,
                "book_worst": b_worst,
            })
            bench_all_nav *= 1 + b_all
            bench_excl_nav *= 1 + b_ex
            bench_rep_nav *= 1 + bench_rep
            book_exp_nav *= 1 + b_exp
            book_stress_nav *= 1 + b_str
            book_worst_nav *= 1 + b_worst
            book_rep_nav *= 1 + book_rep
            for s in unsc:
                unsc_detail.append({
                    "q_from": q["from"], "sym": s,
                    "ret": cumret(P, s, d0, d1),
                    "last_raw": last_raw.get(s)})

        tot = lambda nav: nav - 1.0
        rep_book = sim["total_ret"]
        rep_bench = sim["bench_ret"]
        rep_excess = sim["excess"]
        out = {
            "reported": {"book": rep_book, "bench": rep_bench,
                         "excess": rep_excess},
            "bench_all_total": tot(bench_all_nav),
            "bench_excl_total": tot(bench_excl_nav),
            "bench_rep_compound": tot(bench_rep_nav),
            "bench_bias_pp": (tot(bench_all_nav) - tot(bench_rep_nav))
                             * 100,
            "book": {
                "reported_total": rep_book,
                "expected_total": tot(book_exp_nav),
                "stress_total": tot(book_stress_nav),
                "worst_total": tot(book_worst_nav),
                "rep_compound_check": tot(book_rep_nav),
            },
            "excess": {},
            "quarters": rows,
            "unscorable_detail": unsc_detail,
        }
        for name, bnav in (("expected", book_exp_nav),
                           ("stress", book_stress_nav),
                           ("worst", book_worst_nav)):
            out["excess"][name] = {
                "book_total": tot(bnav),
                "excess_vs_bench_all": tot(bnav) - tot(bench_all_nav),
                "excess_vs_bench_rep": tot(bnav) - rep_bench,
            }
        out["excess"]["reported"] = {"excess": rep_excess}
        results["scorers"][scorer] = out
        print(f"{scorer}: bench_all={out['bench_all_total']*100:+.1f}% "
              f"bench_rep={rep_bench*100:+.1f}% "
              f"book_exp={out['book']['expected_total']*100:+.1f}% "
              f"book_worst={out['book']['worst_total']*100:+.1f}%",
              flush=True)

    # updated survivorship bound: current80 leg unchanged; pit excess
    # recomputed vs the honest bench under each book scenario.
    results["survivorship_bound_updated"] = {}
    for scorer in ("v1abs", "rank"):
        cur = sims[f"current80:{scorer}"]["excess"]
        pit = results["scorers"][scorer]
        b = {"reported": cur - pit["reported"]["excess"]}
        for name in ("expected", "stress", "worst"):
            b[name] = cur - pit["excess"][name]["excess_vs_bench_all"]
        results["survivorship_bound_updated"][scorer] = {
            "current80_excess": cur, **b}

    out_json = OUT_DIR / f"pit-universe-delisted-{datetime.now():%Y-%m-%d}.json"
    out_json.write_text(json.dumps(results, indent=1, default=str))
    print("wrote", out_json, flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
