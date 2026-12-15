#!/usr/bin/env python3
"""PIT-native liquidity-premium God candidate scorer.

Card god-pit-native-liquidity-premium (Tony directive 2026-12-14:
"card them all, compute is cheap, elimination is quick"). Unlike the
retired neglect-liquidity rescore — which restricted picks to TRUE
index members via set_constituents_pit.csv — this candidate treats
ALL listed names as the universe: every symbol harvested into
data/set_pit_stocks/ (the siamchart archive keeps delisted names for
the days they traded), gated only by the 45-day liveness rule. There
is no membership dimension, so current-constituent lookahead is
impossible by construction.

Hypothesis: bottom-turnover decile/quintile earns a liquidity premium
vs the equal-weight all-universe benchmark.

Contract (same as score_wave1.py / score_wave1_pit.py):
  * score = -trailing median daily turnover (THB), 252d window,
    min 126 periods; turnover = close * volume
  * month-end close rebalance, equal weight, drift between
    rebalances, 0.15% x portfolio turnover cost
  * window 2016-01-04 -> data end
  * delist convention: ffill freeze at last close; held names drop at
    next rebalance

Benchmarks:
  * bench_ew: daily equal-weight mean return across the live
    (liveness-gated) universe, gross (no rebalance cost) — the
    "universe" leg of the contract
  * bench_median: daily cross-sectional MEDIAN stock return, gross —
    the literal "universe median" reference for the hypothesis

Variants:
  * decile  — bottom 10% of eligible scored names each rebalance
  * quintile— bottom 20%
  * bottom10— fixed bottom-10 (continuity with neglect-liquidity)
  * decile + liquidity floors 1M/5M/10M/50M THB/day (executable-size
    sensitivity: does the premium survive tradability gates?)

Oracle capture reuses score_wave1 position-episode builders +
oracle_replay.basket_position_episodes for the decile + quintile
variants.

Run on tony-dell (data is gitignored, lives in the exec checkout):
  .venv/bin/python score_god_pit_liq.py \
      --data ~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/data \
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

import score_wave1 as sw          # noqa: E402
import oracle_replay as oracle   # noqa: E402

STOCKS_SUB = "set_pit_stocks"
BENCH_CAL = "set100.csv"        # trading calendar only
UNIVERSE_LABEL = "all_pit_listed"
LIVE_DAYS = 45
COST = sw.COST_BASKET
START = "2016-01-04"

FRACTIONS = {"decile": 0.10, "quintile": 0.20}
FLOORS = [0, 1_000_000, 5_000_000, 10_000_000, 50_000_000]
SUBPERIODS = [("2016-2018", "2016-01-04", "2018-12-31"),
              ("2019-2021", "2019-01-01", "2021-12-31"),
              ("2022-2024", "2022-01-01", "2024-12-31"),
              ("2025-end", "2025-01-01", None)]


def raw_span(raw_close):
    """Per-ticker (first_raw_date, last_raw_date) on the raw panel."""
    first, last = {}, {}
    for c in raw_close.columns:
        s = raw_close[c].dropna()
        if len(s):
            first[c] = s.index[0]
            last[c] = s.index[-1]
        else:
            first[c] = last[c] = None
    return first, last


def make_gate(first_raw, last_raw, live_days=LIVE_DAYS):
    """eligible(d) -> all tickers whose raw series covers d: listed on
    or before d and last raw row within live_days calendar days.
    No index-membership dimension."""
    cache = {}

    def eligible(d):
        ds = str(d.date())
        if ds not in cache:
            cache[ds] = {t for t in last_raw
                         if first_raw[t] is not None
                         and first_raw[t] <= d
                         and last_raw[t] is not None
                         and (d - last_raw[t]).days <= live_days}
        return cache[ds]

    return eligible


def ew_bench(P, eligible, kind="mean"):
    """Daily equal-weight (mean) or median stock return across the
    live universe -> cumulative equity curve on P.index."""
    rets = P.pct_change()
    eq = pd.Series(1.0, index=P.index)
    prev = 1.0
    out = []
    for d in P.index:
        r = rets.loc[d]
        r = r[r.index.isin(eligible(d))].dropna()
        v = float(r.mean() if kind == "mean" else r.median()) \
            if len(r) else 0.0
        prev *= 1 + v
        out.append(prev)
    return pd.Series(out, index=P.index)


def run_monthly_dyn(P, bench, score, start, end=None, frac=None,
                    topn=None, cost=COST, eligible=None):
    """score_wave1_pit.run_monthly_score_pit + fractional pick count.

    frac: pick bottom frac of eligible scored names (ceil).
    topn: fixed count (mutually exclusive with frac).
    """
    assert (frac is None) != (topn is None)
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
            n = (max(1, int(np.ceil(frac * len(sc_)))) if frac is not None
                 else topn)
            pick = sc_.nlargest(min(n, len(sc_))).index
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


def subperiod_table(led):
    """Per-chunk total return / sharpe / maxdd for strategy + bench."""
    eq = pd.Series(led["eq"].astype(float).values,
                   index=pd.to_datetime(led["date"]))
    beq = pd.Series(led["bench_eq"].astype(float).values, index=eq.index)
    out = {}
    for name, s, e in SUBPERIODS:
        sub = eq[(eq.index >= s) & (eq.index <= (e or "2100"))]
        bsub = beq.loc[sub.index]
        if len(sub) < 20:
            continue
        dr = sub.pct_change().dropna()
        bdr = bsub.pct_change().dropna()
        out[name] = {
            "strat_total_ret_pct": sw.r2(
                (sub.iloc[-1] / sub.iloc[0] - 1) * 100),
            "strat_sharpe": sw.r2(
                dr.mean() / dr.std() * np.sqrt(252))
            if len(dr) > 2 and dr.std() else None,
            "strat_maxdd_pct": sw.r2(
                (sub / sub.cummax() - 1).min() * 100),
            "bench_total_ret_pct": sw.r2(
                (bsub.iloc[-1] / bsub.iloc[0] - 1) * 100),
            "bench_sharpe": sw.r2(
                bdr.mean() / bdr.std() * np.sqrt(252))
            if len(bdr) > 2 and bdr.std() else None,
        }
    return out


def bench_stats(bench_eq_series, led):
    """Stats for an auxiliary bench curve normalized like bench_eq."""
    b = bench_eq_series.copy()
    idx = pd.to_datetime(led["date"])
    b = b.reindex(idx).ffill()
    if b.isna().all():
        return None
    b0 = b.dropna().iloc[0]
    bn = b / b0
    dr = bn.pct_change().dropna()
    return {
        "total_ret_pct": sw.r2((bn.iloc[-1] / bn.iloc[0] - 1) * 100),
        "sharpe": sw.r2(dr.mean() / dr.std() * np.sqrt(252))
        if len(dr) > 2 and dr.std() else None,
        "maxdd_pct": sw.r2((bn / bn.cummax() - 1).min() * 100),
    }


def evaluate_variant(P, L, bench_ew, bench_med, first_raw, last_raw,
                     label, frac=None, topn=None, floor=0.0, start=START,
                     end=None, live_days=LIVE_DAYS):
    """One strategy variant -> metrics, ledger, picks."""
    warm_start = pd.Timestamp(start) - pd.DateOffset(years=2)
    Pw = P[P.index >= warm_start]
    Lw = L[L.index >= warm_start]
    score = -Lw
    if floor > 0:
        score = score.where(Lw >= floor)  # below-floor -> NaN -> unpickable
    gate = make_gate(first_raw, last_raw, live_days=live_days)
    end = end or str(Pw.index[-1].date())
    led, final_eq, picks = run_monthly_dyn(
        Pw, bench_ew, score, start, end, frac=frac, topn=topn,
        eligible=gate)
    metrics = sw.equity_metrics(led, final_eq, picks)
    n_elig = []
    for ds in picks:
        d = pd.Timestamp(ds)
        if d in Lw.index:
            sc_ = score.loc[d].dropna()
            sc_ = sc_[sc_.index.isin(gate(d))]
            n_elig.append(len(sc_))
    metrics.update({
        "universe": f"ALL listed names in {STOCKS_SUB} minus index "
                    f"tickers ({UNIVERSE_LABEL}); liveness<={live_days}d; "
                    f"NO index-membership gate",
        "selection": (f"bottom-{int(frac*100)}% by trailing median "
                      f"turnover" if frac is not None else
                      f"bottom-{topn} by trailing median turnover"),
        "liquidity_floor_thb_per_day": floor or None,
        "median_n_eligible_at_rebalance": sw.r2(
            float(np.median(n_elig))) if n_elig else None,
        "bench_ew": "daily equal-weight mean of live-universe "
                    "stock returns, gross",
        "bench_median": bench_stats(bench_med, led),
        "score": "neglect: -median_turnover_252d(min126)",
        "membership_gate": "none — all listed PIT names",
        "cost_model": "0.15% x portfolio turnover at rebalance",
        "rebalance": "month-end close; new weights earn next day",
        "delist_convention": "exit at last close via ffill freeze; "
                             "no terminal-loss haircut; held names "
                             "drop at next rebalance",
        "subperiods": subperiod_table(led),
    })
    l_at_pick = []
    for ds, names in picks.items():
        d = pd.Timestamp(ds)
        if names and d in Lw.index:
            vals = Lw.loc[d, names].dropna()
            if len(vals):
                l_at_pick.append(float(vals.median()))
    if l_at_pick:
        metrics["pick_median_turnover_m_thb"] = {
            "median": sw.r2(np.median(l_at_pick) / 1e6, 1),
            "p10": sw.r2(np.percentile(l_at_pick, 10) / 1e6, 1),
        }
    return metrics, led, picks


def oracle_for(P, raw_close, picks, label, end):
    lots, paths, n_skipped = sw.build_position_lots(
        P, raw_close, picks, "god-pit-liquidity-premium", label, end)
    episodes = sw.build_position_episodes(lots, paths)
    pos_eps = oracle.basket_position_episodes(episodes, paths)
    agg = oracle.aggregate(pos_eps)
    return pos_eps, agg, lots, paths, episodes, n_skipped


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True,
                    help="gold-lab data dir (has set_pit_stocks/ + "
                         "set100.csv calendar)")
    ap.add_argument("--out", required=True, help="artifact output dir")
    ap.add_argument("--start", default=START)
    ap.add_argument("--end", default=None)
    ap.add_argument("--live-days", type=int, default=LIVE_DAYS)
    args = ap.parse_args()

    data_dir = Path(args.data)
    outdir = Path(args.out)
    outdir.mkdir(parents=True, exist_ok=True)

    P, L, _bench_csv_unused, raw_close, _dir = sw.load_stock_panel(
        data_dir, STOCKS_SUB, BENCH_CAL)
    first_raw, last_raw = raw_span(raw_close)
    gate = make_gate(first_raw, last_raw, live_days=args.live_days)
    print(f"panel: {P.shape[1]} tickers x {len(P.index)} days "
          f"[{P.index[0].date()} -> {P.index[-1].date()}]",
          file=sys.stderr)

    bench_ew = ew_bench(P, gate, kind="mean")
    bench_med = ew_bench(P, gate, kind="median")
    (outdir / "bench_ew_universe.csv").write_text(
        bench_ew.to_csv(header=["bench_ew"]))
    (outdir / "bench_median_universe.csv").write_text(
        bench_med.to_csv(header=["bench_median"]))

    end = args.end or str(P.index[-1].date())
    results = {}
    ledgers = {}
    oracle_eps_all = []
    oracle_aggs = {}
    lot_frames, path_frames, ep_frames = [], [], []

    variants = []
    for name, frac in FRACTIONS.items():
        variants.append((name, dict(frac=frac)))
    variants.append(("bottom10", dict(topn=10)))
    for fl in FLOORS[1:]:
        variants.append((f"decile_floor{int(fl/1e6)}m",
                         dict(frac=0.10, floor=float(fl))))

    warm_start = pd.Timestamp(args.start) - pd.DateOffset(years=2)
    Pw = P[P.index >= warm_start]
    raw_w = raw_close[raw_close.index >= warm_start]

    for vname, kw in variants:
        with_oracle = vname in ("decile", "quintile")
        metrics, led, picks = evaluate_variant(
            P, L, bench_ew, bench_med, first_raw, last_raw,
            UNIVERSE_LABEL, start=args.start, end=args.end,
            live_days=args.live_days, **kw)
        led.to_csv(outdir / f"ledger_{vname}.csv", index=False)
        results[vname] = metrics
        ledgers[vname] = (led, picks)
        if with_oracle:
            pos_eps, agg, lots, paths, episodes, n_skipped = oracle_for(
                Pw, raw_w, picks, vname, end)
            results[vname]["position_lots"] = int(len(lots))
            results[vname]["position_episodes"] = int(len(episodes))
            results[vname]["position_lots_skipped_unmarkable_entry"] = \
                int(n_skipped)
            for e in pos_eps:
                e["variant"] = vname
            oracle_eps_all.extend(pos_eps)
            oracle_aggs[vname] = agg
            lot_frames.append(lots)
            path_frames.append(paths)
            ep_frames.append(episodes)
        print(f"[{vname}] ret={metrics['total_ret_pct']}% "
              f"bench={metrics['benchmark']['total_ret_pct']}% "
              f"sharpe={metrics['sharpe']} dd={metrics['maxdd_pct']}%",
              file=sys.stderr)

    if lot_frames:
        pd.concat(lot_frames, ignore_index=True).to_csv(
            outdir / "basket-position-lots-pit.csv", index=False)
        pd.concat(path_frames, ignore_index=True).to_csv(
            outdir / "basket-position-paths-pit.csv", index=False)
        pd.concat(ep_frames, ignore_index=True).to_csv(
            outdir / "basket-position-episodes-pit.csv", index=False)

    if oracle_eps_all:
        pd.DataFrame(oracle_eps_all).to_csv(
            outdir / "pit-oracle-episodes.csv", index=False)
    oracle_payload = {
        "schema_version": "trading-strategy-oracle-replay/v1",
        "generated_at": pd.Timestamp.now(tz="UTC").isoformat(
            timespec="seconds"),
        "method": "canonical closed economic-position replay over "
                  "chained constituent close_oracle paths; actual and "
                  "oracle returns net of 0.15%-per-side cost",
        "pit_universe": "all listed names (set_pit_stocks), "
                        "liveness-gated, no membership dimension",
        "window": [args.start, end],
        "summaries": oracle_aggs,
    }
    (outdir / "pit-oracle-replay.json").write_text(
        json.dumps(oracle_payload, indent=2) + "\n")

    scorecard = {
        "schema_version": "god-pit-liquidity-premium/v1",
        "generated_at": pd.Timestamp.now(tz="UTC").isoformat(
            timespec="seconds"),
        "strategy": "god-pit-liquidity-premium",
        "card": "god-pit-native-liquidity-premium",
        "window": [args.start, end],
        "rules": {
            "score": "-median_turnover_252d(min126), turnover=close*volume",
            "selection": "bottom decile / quintile / fixed-10 of "
                         "eligible names at month-end close",
            "weighting": "equal weight, drift between rebalances",
            "cost": "0.15% x portfolio turnover",
            "cash_policy": "flat before first rebalance / <1 eligible",
        },
        "universe": {
            "source": f"data/{STOCKS_SUB} minus index tickers",
            "gate": f"liveness <= {args.live_days} calendar days on "
                    "raw series; NO index-membership gate",
            "pit_note": "PIT by construction: universe = all names "
                        "with valid PIT price+turnover data; no "
                        "current-constituent lookahead possible",
        },
        "benchmarks": {
            "primary": "bench_ew_universe.csv — daily EW mean of "
                       "live-universe returns (gross)",
            "secondary": "bench_median_universe.csv — daily "
                         "cross-sectional median (gross)",
        },
        "variants": results,
        "oracle": oracle_aggs,
    }
    (outdir / "pit-scorecard.json").write_text(
        json.dumps(scorecard, indent=2) + "\n")
    print(json.dumps({"wrote": str(outdir),
                      "variants": {k: {"ret": v["total_ret_pct"],
                                       "bench": v["benchmark"]
                                       ["total_ret_pct"],
                                       "sharpe": v["sharpe"],
                                       "maxdd": v["maxdd_pct"]}
                                   for k, v in results.items()}},
                     indent=2))


if __name__ == "__main__":
    main()
