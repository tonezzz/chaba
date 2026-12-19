#!/usr/bin/env python3
"""Low-vol anomaly implementability study — card lab-lowvol-paper-promotion
Leg A (backtest -> tradable). Follow-up to lab-set-microstructure-study
(OPS-1734): the lowvol_quintile survivor (+702.7pp vs SET50, PIT universe)
passed the placebo + liquidity-floor gates; this asks whether it survives
REAL implementation.

Legs (card spec):
  1. BASKET MEMBERSHIP — what does the quintile actually hold? per-pick
     turnover (63d median THB/day), price, sector skew (set_pit_sectors.csv),
     SET50/SET100 index membership (set_constituents_pit.csv, BoP).
     Market cap is NOT computable (CSV panels carry no shares-outstanding
     column) — turnover + index membership are the size/liquidity proxies;
     stated honestly in the report.
  2. COST SENSITIVITY — study cost = 0.35%/side (~0.70% RT on traded
     notional). Re-run the identical deterministic sim at cost_side
     0.25/0.50/0.75%/side (= 0.5/1.0/1.5% RT) — 'top' mode ignores rng so
     picks are identical; only the cost drag changes.
  3. CONCENTRATION CURVE — quintile (~20% of eligible) -> decile ->
     fixed top-K {5,10,15,20,25,30,40,50}: does the premium survive
     basket concentration (the operationally realistic vehicle)?
  4. CAPACITY — pick-turnover distribution vs book size; participation
     math is reported, the book-size judgment lives in the report.

Reuses microstructure_factor_study.py VERBATIM for data loading, factor
construction, eligibility, and the share-count sim (import, not copy) —
any convention drift vs the parent study is impossible by construction.

Run (on tony-dell exec checkout, or anywhere with the data dirs):
  .venv/bin/python research/lowvol_implementability.py \
      --out ../../docs/reports/lowvol-promotion-2026-12-19
"""
import argparse
import json
import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import microstructure_factor_study as mfs          # noqa: E402

TOPKS = [5, 10, 15, 20, 25, 30, 40, 50]
COST_SIDES = [0.0025, 0.0035, 0.0050, 0.0075]       # = 0.5/0.7/1.0/1.5% RT


def build_turnover_panel(native, cal, tickers):
    """Trailing-63td median daily turnover (close*volume, THB) — identical
    to microstructure_factor_study.build_variants' TV block."""
    tv = {}
    for t in tickers:
        d = native.get(t)
        if d is None:
            continue
        to = (d["close"] * d["volume"]).replace(
            [np.inf, -np.inf], np.nan)
        tv[t] = to.rolling(63, min_periods=40).median() \
            .reindex(cal, method="ffill")
    return pd.DataFrame(tv).sort_index().reindex(columns=tickers)


def masked_topk(score, cal, rebal_dates, k):
    """Numpy copy of the score panel where, at each rebalance row, only
    the top-k finite scores survive (rest -> NaN). simulate_np with
    frac=1.0 then picks exactly those k names EW. Ties at the k-th
    boundary resolve by stable argsort order (deterministic)."""
    arr = score.to_numpy(dtype=float).copy()
    for d in rebal_dates:
        if d not in cal:
            continue
        ri = cal.get_loc(d)
        row = arr[ri]
        fin = np.flatnonzero(np.isfinite(row))
        if len(fin) <= k:
            continue
        vals = row[fin]
        order = np.argsort(-vals, kind="stable")
        keep = np.zeros(len(fin), dtype=bool)
        keep[order[:k]] = True
        arr[ri, fin[~keep]] = np.nan
    return arr


def membership_table(picks_log, tickers, cal, TV, PV, RAW, sectors,
                     constituents):
    """Per (rebalance, pick) stats dataframe."""
    # (index, symbol) -> sorted list of (valid_from, valid_to|NaT)
    idx_map = {}
    if constituents is not None and len(constituents):
        for idx_name in constituents["index"].unique():
            sub = constituents[constituents["index"] == idx_name]
            m = {}
            for sym, vf, vt in zip(sub["symbol"],
                                   pd.to_datetime(sub["valid_from"]),
                                   pd.to_datetime(sub["valid_to"],
                                                  errors="coerce")):
                m.setdefault(sym, []).append((vf, vt))
            idx_map[idx_name] = m

    def member_on(t, idx, d):
        for vf, vt in idx_map.get(idx, {}).get(t, []):
            if vf <= d and (pd.isna(vt) or d <= vt):
                return True
        return False

    rows = []
    for ds, sel in picks_log.items():
        d = pd.Timestamp(ds)
        if d not in cal:
            continue
        ci = cal.get_loc(d)
        for i in sel:
            t = tickers[i]
            pv = PV.iat[ci, i]
            tv = TV.iat[ci, i]
            rw = RAW.iat[ci, i]
            rows.append({
                "rebalance": ds,
                "ticker": t,
                "pvol": round(float(pv), 5) if np.isfinite(pv) else None,
                "turnover_63d_thb": round(float(tv), 0)
                if np.isfinite(tv) else None,
                "close": round(float(rw), 2)
                if np.isfinite(rw) else None,
                "sector": sectors.get(t),
                "in_SET50": member_on(t, "SET50", d),
                "in_SET100": member_on(t, "SET100", d),
            })
    return pd.DataFrame(rows)


def era_excess(met):
    return {k: v["excess_pp"] for k, v in met.items() if k != "full"}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--gold-data", default=mfs.GOLD_DATA,
                    help="gold-thb-usd-causality data dir")
    ap.add_argument("--pit-dir", default=None,
                    help="set_pit_stocks_tr dir (default: <gold-data>/"
                         "set_pit_stocks_tr)")
    ap.add_argument("--bench", default="set50.csv")
    ap.add_argument("--sectors", default="set_pit_sectors.csv")
    ap.add_argument("--constituents", default="set_constituents_pit.csv")
    ap.add_argument("--out", required=True)
    ap.add_argument("--start", default="2001-10-01")
    ap.add_argument("--end", default=None)
    ap.add_argument("--topks", default=",".join(map(str, TOPKS)))
    ap.add_argument("--cost-sides", default=",".join(map(str, COST_SIDES)))
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    end = a.end or "2100-01-01"

    pit_dir = a.pit_dir or os.path.join(a.gold_data,
                                        "set_pit_stocks_tr")
    bench = pd.read_csv(os.path.join(a.gold_data, a.bench),
                        parse_dates=["date"]).set_index("date")[
        "close"].astype(float).sort_index()
    bench = bench[bench.index >= pd.Timestamp(a.start)
                  - pd.DateOffset(years=3)]
    cal = bench.index

    print(f"loading universe {pit_dir}", flush=True)
    panels, native, first, last = mfs.load_universe(pit_dir, bench)
    tickers = list(panels["trp"].columns)
    print(f"  tickers={len(tickers)} cal={len(cal)}", flush=True)
    TRW = panels["trp"].to_numpy(dtype=float)

    # identical variant construction to the parent study (margin=None
    # -> pledged variants skipped, we only need the vol family)
    variants = mfs.build_variants(panels, native, first, last, cal,
                                  None, "pit")
    score_q, frac_q, _ = variants["lowvol_quintile"]
    score_d, frac_d, _ = variants["lowvol_decile"]
    S_q = score_q.to_numpy(dtype=float)
    S_d = score_d.to_numpy(dtype=float)

    rebal = mfs.month_end_dates(cal, a.start, end)
    rng = np.random.default_rng(7)

    summary = {"config": {
        "start": a.start, "end": a.end, "frac": frac_q,
        "decile_frac": frac_d, "cost_side_base": mfs.COST_SIDE,
        "pit_dir": pit_dir, "bench": a.bench,
        "note": "Leg A implementability — same engine/factors as "
                "microstructure_factor_study.py (imported verbatim)"},
        "baseline_check": {}, "cost_sensitivity": [],
        "concentration": [], "membership": {}, "capacity": {}}

    # ---- baseline reproduction check + cost sensitivity --------------
    cost_rows = []
    for cs in [float(x) for x in a.cost_sides.split(",") if x]:
        led, picks, trows = mfs.simulate_np(
            TRW, cal, S_q, rebal, bench, "top", frac_q, rng,
            cost_side=cs)
        met = mfs.all_metrics(led, a.start, end)
        to = pd.DataFrame(trows)["turnover"]
        rec = {
            "cost_side": cs,
            "rt_pct_on_traded": round(cs * 2 * 100, 2),
            "excess_pp": met["full"]["excess_pp"],
            "strat_total_ret_pct": met["full"]["strat_total_ret_pct"],
            "strat_sharpe": met["full"]["strat_sharpe"],
            "maxdd_pct": met["full"]["strat_maxdd_pct"],
            "era_excess_pp": era_excess(met),
            "turnover_mean": round(float(to.mean()), 4),
            "turnover_median": round(float(to.median()), 4),
            "turnover_p90": round(float(to.quantile(0.9)), 4),
            "turnover_max": round(float(to.max()), 4),
            "n_rebalances": int(len(to)),
        }
        cost_rows.append(rec)
        if abs(cs - mfs.COST_SIDE) < 1e-9:
            summary["baseline_check"] = {
                "excess_pp": met["full"]["excess_pp"],
                "strat_total_ret_pct":
                    met["full"]["strat_total_ret_pct"],
                "expected_excess_pp_from_study": 702.7,
            }
        print(f"cost_side={cs}: excess={met['full']['excess_pp']}pp "
              f"to_mean={to.mean():.3f}", flush=True)
    summary["cost_sensitivity"] = cost_rows

    # ---- concentration curve ------------------------------------------
    conc_rows = []
    for k in [int(x) for x in a.topks.split(",") if x]:
        Sk = masked_topk(score_q, cal, rebal, k)
        led, picks, trows = mfs.simulate_np(
            TRW, cal, Sk, rebal, bench, "top", 1.0, rng,
            cost_side=mfs.COST_SIDE)
        met = mfs.all_metrics(led, a.start, end)
        conc_rows.append({
            "variant": f"top{k}", "n_pick": k,
            "excess_pp": met["full"]["excess_pp"],
            "strat_total_ret_pct": met["full"]["strat_total_ret_pct"],
            "strat_sharpe": met["full"]["strat_sharpe"],
            "maxdd_pct": met["full"]["strat_maxdd_pct"],
            "era_excess_pp": era_excess(met),
        })
        print(f"topk={k}: excess={met['full']['excess_pp']}pp",
              flush=True)
    # decile reference (frac=0.10, variable count) alongside fixed-K
    led, _, _ = mfs.simulate_np(TRW, cal, S_d, rebal, bench, "top",
                                frac_d, rng, cost_side=mfs.COST_SIDE)
    met = mfs.all_metrics(led, a.start, end)
    conc_rows.append({
        "variant": f"decile_frac{frac_d}", "n_pick": None,
        "excess_pp": met["full"]["excess_pp"],
        "strat_total_ret_pct": met["full"]["strat_total_ret_pct"],
        "strat_sharpe": met["full"]["strat_sharpe"],
        "maxdd_pct": met["full"]["strat_maxdd_pct"],
        "era_excess_pp": era_excess(met),
    })
    # quintile reference row for the curve
    led, _, _ = mfs.simulate_np(TRW, cal, S_q, rebal, bench, "top",
                                frac_q, rng, cost_side=mfs.COST_SIDE)
    met = mfs.all_metrics(led, a.start, end)
    conc_rows.append({
        "variant": f"quintile_frac{frac_q}", "n_pick": None,
        "excess_pp": met["full"]["excess_pp"],
        "strat_total_ret_pct": met["full"]["strat_total_ret_pct"],
        "strat_sharpe": met["full"]["strat_sharpe"],
        "maxdd_pct": met["full"]["strat_maxdd_pct"],
        "era_excess_pp": era_excess(met),
    })
    summary["concentration"] = conc_rows

    # ---- membership stats ----------------------------------------------
    led, picks_log, trows = mfs.simulate_np(
        TRW, cal, S_q, rebal, bench, "top", frac_q, rng,
        cost_side=mfs.COST_SIDE)
    PV = score_q * -1.0                        # back to +pvol (masked)
    TV = build_turnover_panel(native, cal, tickers)
    sectors = {}
    sec_path = os.path.join(a.gold_data, a.sectors)
    if os.path.exists(sec_path):
        sdf = pd.read_csv(sec_path)
        sectors = dict(zip(sdf["symbol"],
                           sdf["sector_th"].fillna(sdf["sector"])))
    cst_path = os.path.join(a.gold_data, a.constituents)
    constituents = pd.read_csv(cst_path) if os.path.exists(cst_path) \
        else pd.DataFrame()
    mtab = membership_table(picks_log, tickers, cal, TV, PV,
                            panels["raw"], sectors, constituents)
    if len(mtab):
        mtab.to_csv(os.path.join(a.out, "pick_stats.csv"), index=False)
        to = mtab["turnover_63d_thb"].dropna()
        per_rb = mtab.groupby("rebalance").size()
        summary["membership"] = {
            "n_rebalances": int(mtab["rebalance"].nunique()),
            "n_picks_total": int(len(mtab)),
            "n_distinct_names": int(mtab["ticker"].nunique()),
            "picks_per_rebalance_mean": round(float(per_rb.mean()), 1),
            "picks_per_rebalance_min": int(per_rb.min()),
            "picks_per_rebalance_max": int(per_rb.max()),
            "turnover_63d_thb": {
                "p10": round(float(to.quantile(0.10)), 0),
                "p25": round(float(to.quantile(0.25)), 0),
                "p50": round(float(to.quantile(0.50)), 0),
                "p75": round(float(to.quantile(0.75)), 0),
                "p90": round(float(to.quantile(0.90)), 0),
                "mean": round(float(to.mean()), 0),
            },
            "pct_in_SET50": round(float(mtab["in_SET50"].mean() * 100), 1),
            "pct_in_SET100":
                round(float(mtab["in_SET100"].mean() * 100), 1),
            "sector_share": (mtab["sector"].value_counts(normalize=True)
                             .round(4).to_dict()),
            "current_basket": mtab[mtab["rebalance"]
                                   == mtab["rebalance"].max()] \
                [["ticker", "pvol", "turnover_63d_thb", "close",
                  "sector", "in_SET50", "in_SET100"]].to_dict("records"),
        }
        # capacity math vs declared book sizes (report interprets)
        p10_to = float(to.quantile(0.10))
        med_to = float(to.median())
        n_avg = float(per_rb.mean())
        for nav_m in (1, 5, 10, 50):
            pos = nav_m * 1e6 / n_avg
            summary["capacity"][f"nav_{nav_m}m_thb"] = {
                "avg_position_thb": round(pos, 0),
                "p10_name_turnover_thb_day": round(p10_to, 0),
                "median_name_turnover_thb_day": round(med_to, 0),
                "participation_at_p10_pct":
                    round(pos / p10_to * 100, 3) if p10_to else None,
            }

    with open(os.path.join(a.out, "implementability_summary.json"),
              "w") as f:
        json.dump(summary, f, indent=2)
    pd.DataFrame(conc_rows).to_csv(
        os.path.join(a.out, "concentration_curve.csv"), index=False)
    pd.DataFrame(cost_rows).to_csv(
        os.path.join(a.out, "cost_sensitivity.csv"), index=False)
    print(f"wrote {a.out}/implementability_summary.json", flush=True)


if __name__ == "__main__":
    main()
