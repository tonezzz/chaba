#!/usr/bin/env python3
"""PIT-universe rescore for Wave-1 basket strategies.

Card neglect-pit-universe-rescore: re-run the Neglect/Liquidity
selection (liquidity-ascending basket per strategy-registry.json
exact_rules) on the TRUE point-in-time universe — same gates as
live/set_pit_factor_paper.py used for mom6:

  * membership_on(index, date) from data/set_constituents_pit.csv
  * 45-day liveness rule on the raw price series
  * prices/turnover from data/set_pit_stocks/ (delisted names kept
    for the days they traded)

Window 2016-01-04 -> data end (2026-12-11). SET100 PIT is primary,
SET50 PIT is sensitivity. Benchmarks are the matching index CSVs
(set100.csv / set50.csv), same convention as score_wave1.py.

Position lots/paths/episodes reuse score_wave1.py builders so the
existing oracle_replay.py episode machinery applies unchanged.

Run on tony-dell (data lives there):
  python3 score_wave1_pit.py --data ~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/data \
      --pit-csv ~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/data/set_constituents_pit.csv \
      --out <report-dir>
"""
import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT.parent / "gold-thb-usd-causality" / "live"))

import score_wave1 as sw          # noqa: E402
import oracle_replay as oracle   # noqa: E402
import set_constituents as sc    # noqa: E402

STOCKS_SUB = "set_pit_stocks"
UNIVERSES = [
    # (membership index, benchmark csv, artifact universe label)
    ("SET100", "set100.csv", "pit_set100"),
    ("SET50", "set50.csv", "pit_set50"),
]
LIVE_DAYS = 45
TOPN = 10


def last_raw_dates(raw_close):
    """Last bench-calendar date with a raw (non-ffilled) close per ticker."""
    out = {}
    for c in raw_close.columns:
        idx = raw_close[c].last_valid_index()
        out[c] = idx if idx is not None and pd.notna(idx) else None
    return out


def make_gate(index, last_raw, live_days=LIVE_DAYS, pit_csv=None):
    """eligible(d) -> set of tickers that are index members on d AND
    have a raw price row within live_days calendar days."""
    cache = {}

    def eligible(d):
        ds = str(d.date())
        if ds not in cache:
            cache[ds] = set(sc.members_on(index, ds, path=pit_csv))
        mem = cache[ds]
        return {t for t in mem
                if t in last_raw and last_raw[t] is not None
                and (d - last_raw[t]).days <= live_days}

    return eligible


def run_monthly_score_pit(P, bench, score, start, end=None, topn=TOPN,
                          cost=sw.COST_BASKET, eligible=None):
    """score_wave1.run_monthly_score + optional PIT eligibility gate.

    Identical loop; at each month-end the score cross-section is first
    restricted to tickers allowed by eligible(d) (membership + liveness).
    Empty pick -> flat (cash_policy: flat when <1 eligible name).
    """
    start_ts = pd.Timestamp(start)
    end_ts = pd.Timestamp(end) if end else None
    rebal = set(P.loc[P.index >= start_ts].resample("ME").last().index)
    eq = 1.0
    cur_w = pd.Series(0.0, index=P.columns)
    bidx = bench.index[bench.index >= start_ts]
    if not len(bidx):
        raise ValueError("benchmark has no rows at/after start")
    bench_b0 = float(bench.loc[bidx[0]])
    prev_px = None
    rows, picks = [], {}
    for d in P.index:
        if end_ts is not None and d > end_ts:
            break
        if prev_px is not None and d >= start_ts:
            ret = (P.loc[d] / prev_px - 1).fillna(0.0)
            eq *= 1 + float((cur_w * ret).sum())
            rows.append({
                "date": str(d.date()), "eq": round(eq, 6),
                "bench_eq": round(float(bench.loc[d] / bench_b0), 6),
                "n_hold": int((cur_w > 0).sum()),
                "holdings": ",".join(cur_w[cur_w > 0].index)[:240],
            })
        prev_px = P.loc[d]
        if d in rebal:
            sc_ = score.loc[d].dropna()
            if eligible is not None:
                sc_ = sc_[sc_.index.isin(eligible(d))]
            pick = sc_.nlargest(topn).index
            picks[str(d.date())] = list(pick)
            new_w = pd.Series(0.0, index=P.columns)
            if len(pick):
                new_w[pick] = 1.0 / len(pick)
            turnover = float((new_w - cur_w).abs().sum())
            eq *= 1 - cost * turnover
            cur_w = new_w
            if rows:
                rows[-1]["turnover_bps"] = round(turnover * 1e4, 1)
                rows[-1]["eq"] = round(eq, 6)
    for row in rows:
        row.setdefault("turnover_bps", 0.0)
    return pd.DataFrame(rows), eq, picks


def evaluate_pit(data_dir, index, bench_csv, label, start="2016-01-04",
                 end=None, live_days=LIVE_DAYS, pit_csv=None,
                 price_mode="raw", series_breaks=None):
    P, L, bench, raw_close, dir_sub = sw.load_stock_panel(
        data_dir, STOCKS_SUB, bench_csv, price_mode=price_mode,
        series_breaks=series_breaks)
    warm_start = pd.Timestamp(start) - pd.DateOffset(years=2)
    P = P[P.index >= warm_start]
    L = L[L.index >= warm_start]
    bench = bench[bench.index >= warm_start]
    raw_close = raw_close[raw_close.index >= warm_start]
    score = -L  # neglect-liquidity: ascending trailing median turnover
    last_raw = last_raw_dates(raw_close)
    gate = make_gate(index, last_raw, live_days=live_days, pit_csv=pit_csv)
    end = end or str(P.index[-1].date())
    led, final_eq, picks = run_monthly_score_pit(
        P, bench, score, start, end, eligible=gate)
    metrics = sw.equity_metrics(led, final_eq, picks)
    metrics.update({
        "universe": f"PIT {index} members ({STOCKS_SUB}), "
                    f"live<={live_days}d, bottom-{TOPN} by trailing "
                    f"median turnover",
        "score": "neglect: -median_turnover_252d(min126)",
        "membership_index": index,
        "benchmark_csv": bench_csv,
        "pit_universe_label": label,
        "n_names_panel": int(P.shape[1]),
        "n_rebalances_with_picks": int(sum(1 for v in picks.values()
                                           if v)),
        "cost_model": "0.15% x portfolio turnover at rebalance",
        "rebalance": "month-end close; new weights earn next day",
        "delist_convention": "exit at last close via ffill freeze; "
                             "no terminal-loss haircut; held names "
                             "drop at next rebalance",
    })
    if price_mode == sw.TR_PRICE_MODE:
        metrics["price_mode"] = sw.TR_PRICE_MODE
        metrics["price_panel_dir"] = dir_sub
        metrics["benchmark_price_mode"] = "price-return (index TR n/a)"
    # Diagnostic: median liquidity of picks at selection time.
    l_at_pick = []
    for ds, names in picks.items():
        d = pd.Timestamp(ds)
        if names and d in L.index:
            vals = L.loc[d, names].dropna()
            if len(vals):
                l_at_pick.append(float(vals.median()))
    if l_at_pick:
        metrics["pick_median_turnover_m_thb"] = {
            "median": sw.r2(np.median(l_at_pick) / 1e6, 1),
            "p10": sw.r2(np.percentile(l_at_pick, 10) / 1e6, 1),
        }
    cap = sw.capacity_summary(picks, L)
    if cap:
        metrics["capacity"] = cap
    lot_univ = label + "_tr" if price_mode == sw.TR_PRICE_MODE else label
    lots, paths, n_skipped = sw.build_position_lots(
        P, raw_close, picks, "neglect-liquidity", lot_univ, end)
    episodes = sw.build_position_episodes(lots, paths)
    metrics["position_lots"] = int(len(lots))
    metrics["position_episodes"] = int(len(episodes))
    metrics["position_path_rows"] = int(len(paths))
    metrics["position_lots_skipped_unmarkable_entry"] = int(n_skipped)
    return metrics, led, picks, lots, paths, episodes


def oracle_summary(episodes, paths):
    """Canonical basket-Oracle capture over PIT position episodes."""
    pos_eps = oracle.basket_position_episodes(episodes, paths)
    closed = [e for e in pos_eps]
    agg = oracle.aggregate(closed)
    return pos_eps, agg


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True,
                    help="gold-lab data dir (has set_pit_stocks/ + index csvs)")
    ap.add_argument("--pit-csv", required=True,
                    help="set_constituents_pit.csv path")
    ap.add_argument("--out", required=True, help="artifact output dir")
    ap.add_argument("--start", default="2016-01-04")
    ap.add_argument("--end", default=None)
    ap.add_argument("--live-days", type=int, default=LIVE_DAYS)
    ap.add_argument("--price-mode", choices=["raw", sw.TR_PRICE_MODE],
                    default="raw",
                    help="total-return reads set_pit_stocks_tr CSVs and "
                         "scores on tr_close; benchmark stays "
                         "price-return")
    ap.add_argument("--series-breaks", default=None,
                    help="optional detect_series_breaks.json — masks P "
                         "on detector basis-break dates")
    args = ap.parse_args()

    outdir = Path(args.out)
    outdir.mkdir(parents=True, exist_ok=True)

    results = {}
    lot_frames, path_frames, ep_frames = [], [], []
    oracle_eps_all = []
    oracle_aggs = {}
    sb_cache = {}
    for index, bench_csv, label in UNIVERSES:
        sb = None
        if args.series_breaks:
            if STOCKS_SUB not in sb_cache:
                sb_cache[STOCKS_SUB] = sw.load_series_breaks(
                    args.series_breaks, STOCKS_SUB)
            sb = sb_cache[STOCKS_SUB]
        metrics, led, picks, lots, paths, episodes = evaluate_pit(
            args.data, index, bench_csv, label,
            start=args.start, end=args.end, live_days=args.live_days,
            pit_csv=args.pit_csv, price_mode=args.price_mode,
            series_breaks=sb)
        led.to_csv(outdir / f"ledger_neglect-liquidity_{label}.csv",
                   index=False)
        results[label] = metrics
        lot_frames.append(lots)
        path_frames.append(paths)
        ep_frames.append(episodes)
        pos_eps, agg = oracle_summary(episodes, paths)
        for e in pos_eps:
            e["pit_universe"] = label
        oracle_eps_all.extend(pos_eps)
        oracle_aggs[label] = agg
        print(f"[{label}] ret={metrics['total_ret_pct']}% "
              f"bench={metrics['benchmark']['total_ret_pct']}% "
              f"sharpe={metrics['sharpe']} episodes={len(pos_eps)}",
              file=sys.stderr)

    if lot_frames:
        lots_df = pd.concat(lot_frames, ignore_index=True)
        paths_df = pd.concat(path_frames, ignore_index=True)
        ep_df = pd.concat(ep_frames, ignore_index=True)
        lots_df.to_csv(outdir / "basket-position-lots-pit.csv", index=False)
        paths_df.to_csv(outdir / "basket-position-paths-pit.csv",
                        index=False)
        ep_df.to_csv(outdir / "basket-position-episodes-pit.csv",
                     index=False)

    oracle_df = pd.DataFrame(oracle_eps_all)
    oracle_df.to_csv(outdir / "pit-oracle-episodes.csv", index=False)
    payload = {
        "schema_version": "trading-strategy-oracle-replay/v1",
        "generated_at": pd.Timestamp.now(tz="UTC").isoformat(
            timespec="seconds"),
        "method": "canonical closed economic-position replay over "
                  "chained constituent close_oracle paths; actual and "
                  "oracle returns net of 0.15%-per-side cost",
        "pit_universe": True,
        "live_days": args.live_days,
        "window": [args.start, args.end or "data-end"],
        "summaries": oracle_aggs,
    }
    (outdir / "pit-oracle-replay.json").write_text(
        json.dumps(payload, indent=2) + "\n")

    scorecard = {
        "schema_version": "neglect-pit-rescore/v1",
        "generated_at": pd.Timestamp.now(tz="UTC").isoformat(
            timespec="seconds"),
        "strategy": "neglect-liquidity",
        "window": [args.start, args.end or results[
            UNIVERSES[0][2]]["window"][1]],
        "rules_source": "strategy-registry.json exact_rules "
                        "(liquidity-ascending bottom-10, month-end, "
                        "equal weight, drift, 0.15%xturnover)",
        "pit_gates": {
            "membership": "set_constituents_pit.csv members_on(index,date)",
            "liveness_days": args.live_days,
            "delist": "ffill freeze at last close; drop at next rebalance",
        },
        "universes": results,
        "oracle": oracle_aggs,
    }
    (outdir / "pit-scorecard.json").write_text(
        json.dumps(scorecard, indent=2) + "\n")
    print(json.dumps({"wrote": str(outdir),
                      "universes": {k: {"ret": v["total_ret_pct"],
                                        "bench": v["benchmark"]
                                        ["total_ret_pct"],
                                        "sharpe": v["sharpe"],
                                        "maxdd": v["maxdd_pct"]}
                                    for k, v in results.items()}},
                     indent=2))


if __name__ == "__main__":
    main()
