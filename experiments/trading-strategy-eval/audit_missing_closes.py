#!/usr/bin/env python3
"""Data-quality audit for the Wave-1 basket position evidence layer.

Card trading-data-quality-execution-realism. Quantifies missing and
unexpected closes in two places:

* source panels — the gitignored siamchart stock CSVs under
  <data>/set100_stocks and <data>/set50_stocks (plus the index CSVs the
  scorer reads directly);
* committed path artifacts — basket-position-paths.csv rows where
  close_raw / close_used / close_oracle diverge.

For every affected lot/episode it reports whether the legacy scorer's
return stream (P with NaN -> 0% fill) differs from the explicit
carry-forward policy (ffill the last valid close), and whether Oracle
entry/exit dates land on stale-carried (untradable) marks.

Outputs a JSON summary to stdout (and optionally --json-out) plus a
human-readable section per finding. Read-only: never modifies inputs.
"""
import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import score_wave1 as sw  # noqa: E402  (pandas/numpy only)

IDX = sw.IDX
STALE_MIN_DAYS = 20  # consecutive identical closes flag for review


def audit_source_panels(data_dir):
    """Per-ticker source CSV quality vs the benchmark calendar."""
    data_dir = Path(data_dir)
    out = {}
    for sub, bench_csv in (("set100_stocks", "set100.csv"),
                           ("set50_stocks", "set50.csv")):
        bench_path = data_dir / bench_csv
        if not bench_path.exists():
            out[sub] = {"error": f"missing benchmark {bench_csv}"}
            continue
        bench = pd.read_csv(bench_path, parse_dates=["date"])
        cal = pd.DatetimeIndex(pd.to_datetime(bench["date"]).sort_values())
        tickers = {}
        d = data_dir / sub
        for f in sorted(d.glob("*.csv")):
            t = f.stem
            if t in IDX:
                continue
            df = pd.read_csv(f)
            df["date"] = pd.to_datetime(df["date"])
            df = df.sort_values("date")
            close = pd.to_numeric(df["close"], errors="coerce")
            vol = pd.to_numeric(df.get("volume"), errors="coerce") \
                if "volume" in df else pd.Series(np.nan, index=df.index)
            rec = {
                "rows": int(len(df)),
                "first": str(df["date"].min().date()),
                "last": str(df["date"].max().date()),
                "missing_close_rows": int(close.isna().sum()),
                "nonpositive_close_rows": int((close <= 0).sum()),
                "zero_volume_rows": int((vol == 0).sum()),
            }
            miss_dates = df.loc[close.isna(), "date"]
            rec["missing_close_dates"] = [str(x.date()) for x in miss_dates]
            # calendar coverage vs benchmark inside the ticker's own span
            src_dates = set(df["date"])
            span = cal[(cal >= df["date"].min()) & (cal <= df["date"].max())]
            absent = [d for d in span if d not in src_dates]
            rec["benchmark_days_absent"] = len(absent)
            # longest run of identical closes (suspension/stale flat-line)
            c = close.dropna()
            if len(c) > 1:
                same = (c == c.shift()).astype(int)
                # runs of identical values
                grp = (same != same.shift()).cumsum()
                longest = int(same.groupby(grp).sum().max()) + 1 \
                    if len(same) else 0
                rec["longest_identical_close_run"] = longest
            tickers[t] = rec
        flagged = {t: r for t, r in tickers.items()
                   if r["missing_close_rows"] or r["nonpositive_close_rows"]}
        out[sub] = {
            "benchmark": bench_csv,
            "n_tickers": len(tickers),
            "tickers_with_missing_or_bad_close": flagged,
            "totals": {
                "missing_close_rows": int(sum(
                    r["missing_close_rows"] for r in tickers.values())),
                "nonpositive_close_rows": int(sum(
                    r["nonpositive_close_rows"] for r in tickers.values())),
                "benchmark_days_absent": int(sum(
                    r["benchmark_days_absent"] for r in tickers.values())),
            },
        }
    return out


def audit_paths(paths_csv):
    """Committed basket-position-paths.csv missing-close exposure."""
    paths = pd.read_csv(paths_csv)
    res = {"rows": int(len(paths))}
    res["close_raw_blank"] = int((paths["close_raw"].isna()).sum())
    res["close_used_blank"] = int((paths["close_used"].isna()).sum())
    res["is_ffilled_rows"] = int(paths["is_ffilled"].astype(int).sum())
    res["close_oracle_blank"] = int(paths["close_oracle"].isna().sum())

    lots = paths.groupby("lot_id")
    per_lot = []
    for lid, g in lots:
        n_used_blank = int(g["close_used"].isna().sum())
        n_ffill = int(g["is_ffilled"].astype(int).sum())
        if n_used_blank or n_ffill:
            per_lot.append({
                "lot_id": lid,
                "strategy_id": g["strategy_id"].iloc[0],
                "universe": g["universe"].iloc[0],
                "ticker": g["ticker"].iloc[0],
                "n_is_ffilled": n_ffill,
                "n_close_used_blank": n_used_blank,
                "first_blank_used": str(g.loc[g["close_used"].isna(), "date"]
                                        .min()) if n_used_blank else None,
                "last_blank_used": str(g.loc[g["close_used"].isna(), "date"]
                                       .max()) if n_used_blank else None,
            })
    res["affected_lots"] = per_lot
    res["n_lots_with_ffill"] = sum(1 for l in per_lot if l["n_is_ffilled"])
    res["n_lots_with_blank_used"] = sum(
        1 for l in per_lot if l["n_close_used_blank"])

    # stale-carried marks usable for untradable-fill analysis
    stale = paths[paths["is_ffilled"].astype(int) == 1]
    res["stale_carried_rows"] = int(len(stale))
    res["stale_by_universe"] = stale.groupby("universe").size().to_dict()
    return res, paths


def _panel_variants(data_dir, stocks_sub, bench_csv):
    """Rebuild the scorer price panel both ways:

    legacy_P — exact pre-fix behavior: base_close.reindex(cal,
        method='ffill') on the union-indexed frame (NaN on ticker-absent
        benchmark days);
    policy_P — v3 missing-close policy: same reindex plus bounded
        ffill(limit=MISSING_CLOSE_CARRY_LIMIT).
    Returns (legacy_P, policy_P, bench, L, raw_close) trimmed to the
    basket warmup window, mirroring evaluate_basket.
    """
    data_dir = Path(data_dir)
    px = {}
    for f in sorted((data_dir / stocks_sub).glob("*.csv")):
        ticker = f.stem
        if ticker in IDX:
            continue
        df = pd.read_csv(f, parse_dates=["date"]).set_index("date") \
            .sort_index()
        px[ticker] = df["close"].astype(float)
    bench = pd.read_csv(data_dir / bench_csv, parse_dates=["date"])
    bench = bench.set_index("date")["close"].astype(float).sort_index()
    cal = bench.index
    base_close = pd.DataFrame(px).sort_index()
    legacy_P = base_close.reindex(cal, method="ffill")
    policy_P = legacy_P.ffill(limit=sw.MISSING_CLOSE_CARRY_LIMIT)
    raw_close = base_close.reindex(cal)
    # turnover panel identical to load_stock_panel (needed for picks)
    tv = {}
    for f in sorted((data_dir / stocks_sub).glob("*.csv")):
        ticker = f.stem
        if ticker in IDX:
            continue
        df = pd.read_csv(f, parse_dates=["date"]).set_index("date") \
            .sort_index()
        close = df["close"].astype(float)
        vol = df["volume"].astype(float)
        tv[ticker] = (close * vol).replace([np.inf, -np.inf], np.nan) \
            .dropna()
    T = pd.DataFrame(tv).sort_index()
    L = T.rolling(sw.TURNOVER_WIN,
                  min_periods=sw.TURNOVER_MIN_PERIODS).median()
    L = L.reindex(cal, method="ffill").reindex(columns=policy_P.columns)
    warm = pd.Timestamp("2016-01-04") - pd.DateOffset(years=2)
    legacy_P = legacy_P[legacy_P.index >= warm]
    policy_P = policy_P[policy_P.index >= warm]
    L = L[L.index >= warm]
    bench = bench[bench.index >= warm]
    raw_close = raw_close[raw_close.index >= warm]
    return legacy_P, policy_P, bench, L, raw_close


def scorer_impact(data_dir, report_dir):
    """Compare legacy P (NaN->0% returns) vs the v3 bounded carry-forward
    policy. Locates every (ticker, date) the policy newly marks, every
    day that stays unmarkable (series break > limit), and basket picks
    whose entry-day close is unmarkable under each policy (lots excluded
    under v3, counted in position_lots_skipped_unmarkable_entry)."""
    data_dir = Path(data_dir)
    registry = sw.load_registry()
    out = {"panel_nan_windows": {}, "skipped_entry_lots": {}}
    for sid in ("neglect-liquidity", "liquidity-gated-momentum"):
        defn = sw.strategy_def(registry, sid)
        for univ in [defn["universe"]["primary"]] + \
                list(defn["universe"].get("sensitivity") or []):
            bench_csv = defn["universe"]["benchmarks"][univ]
            legacy_P, policy_P, bench, L, raw_close = _panel_variants(
                data_dir, univ, bench_csv)
            # cells the policy newly marks (legacy NaN -> carried value)
            newly_marked = legacy_P.isna() & policy_P.notna()
            still_nan = legacy_P.isna() & policy_P.isna()
            key = f"{sid}/{univ}"
            per_t, per_t_unmarkable = {}, {}
            for t in policy_P.columns:
                dts = policy_P.index[newly_marked[t]].tolist()
                if dts:
                    per_t[t] = [str(d.date()) for d in dts]
                dts2 = policy_P.index[still_nan[t]].tolist()
                if dts2:
                    # interior breaks only: NaN after the ticker's first
                    # valid mark (leading NaN is pre-first-print)
                    fv = policy_P[t].first_valid_index()
                    interior = [d for d in dts2
                                if fv is not None and d > fv]
                    if interior:
                        per_t_unmarkable[t] = [
                            str(d.date()) for d in interior]
            out["panel_nan_windows"][key] = {
                "n_newly_marked_ticker_days": int(newly_marked.sum().sum()),
                "newly_marked_tickers": {
                    t: {"n": len(v), "first": v[0], "last": v[-1]}
                    for t, v in per_t.items()},
                "n_unmarkable_ticker_days": int(still_nan.sum().sum()),
                "unmarkable_tickers": {
                    t: {"n": len(v), "first": v[0], "last": v[-1]}
                    for t, v in per_t_unmarkable.items()},
            }
            # picks -> entry-day mark check under each policy
            if sid == "neglect-liquidity":
                score = -L
                end = str(policy_P.index[-1].date())
                for pname, P_ in (("legacy", legacy_P),
                                  ("policy", policy_P)):
                    led, final_eq, picks = sw.run_monthly_score(
                        P_, bench, score, "2016-01-04", end)
                    skipped = []
                    for ds, names in picks.items():
                        d = pd.Timestamp(ds)
                        if d not in P_.index:
                            continue
                        for t in names:
                            if t not in P_.columns:
                                continue
                            v = P_.loc[d, t]
                            if not np.isfinite(v) or v <= 0:
                                skipped.append({
                                    "ticker": t, "rebalance_date": ds})
                    out["skipped_entry_lots"].setdefault(key, {})[pname] = \
                        skipped
    return out


def oracle_untradable_fills(report_dir, paths):
    """Flag Oracle episode entry/exit dates that land on stale-carried
    (is_ffilled) marks — prices that could not actually have been
    transacted at during a data gap."""
    ep_path = Path(report_dir) / "wave1-oracle-episodes.csv"
    pos_ep_path = Path(report_dir) / "basket-position-episodes.csv"
    res = {"oracle_episodes": 0, "stale_fill_rows": []}
    if not ep_path.exists():
        return res
    eps = pd.read_csv(ep_path)
    basket_eps = eps[eps["kind"] == "canonical-position-episode-oracle"]
    res["oracle_episodes"] = int(len(basket_eps))
    if basket_eps.empty:
        return res
    stale = set()
    for r in paths[paths["is_ffilled"].astype(int) == 1].itertuples():
        stale.add((r.ticker, str(r.date)[:10]))
    pos_episodes = pd.read_csv(pos_ep_path) if pos_ep_path.exists() \
        else pd.DataFrame()
    ep_dates = {}
    if not pos_episodes.empty:
        for r in pos_episodes.itertuples():
            ep_dates[r.episode_id] = (r.ticker,)
    for r in basket_eps.itertuples():
        ticker = getattr(r, "ticker", None)
        if not ticker or ticker != ticker:
            continue
        for pre in ("hindsight", "constrained"):
            for side in ("entry", "exit"):
                d = getattr(r, f"{pre}_{side}_date", None)
                if isinstance(d, str) and (ticker, d) in stale:
                    res["stale_fill_rows"].append({
                        "episode_id": r.episode_id,
                        "ticker": ticker,
                        "oracle": pre, "side": side, "date": d,
                    })
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True,
                    help="gold-lab data dir (set100_stocks/, set50_stocks/, "
                         "set100.csv, set50.csv, mai.csv, usd_thb.csv)")
    ap.add_argument("--report-dir", required=True,
                    help="dir holding basket-position-*.csv and "
                         "wave1-oracle-episodes.csv")
    ap.add_argument("--json-out", default=None)
    args = ap.parse_args()

    report_dir = Path(args.report_dir)
    paths_csv = report_dir / "basket-position-paths.csv"
    result = {"generated_from": {
        "data": args.data, "report_dir": str(report_dir)}}
    result["source_panels"] = audit_source_panels(args.data)
    if paths_csv.exists():
        pres, paths = audit_paths(paths_csv)
        result["path_artifact"] = pres
        result["scorer_impact"] = scorer_impact(args.data, report_dir)
        result["oracle_untradable_fills"] = oracle_untradable_fills(
            report_dir, paths)
    else:
        result["path_artifact"] = {"error": f"missing {paths_csv}"}

    text = json.dumps(result, indent=2, default=str)
    if args.json_out:
        Path(args.json_out).write_text(text + "\n")
    print(text)


if __name__ == "__main__":
    main()
