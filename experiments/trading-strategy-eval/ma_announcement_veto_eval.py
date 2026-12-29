#!/usr/bin/env python3
"""ma_announcement_veto_eval.py — Causal avoid-veto evaluation for SET M&A
announcements (event-taxonomy class `ma_announcement`, n=428, 2022-2026).

Tests the M&A announcement class as a *long-book avoid-veto* (zero borrow cost):
  1. Event-level forward excess returns vs SET across causal entries
     (E1_causal_open, E2_t0_close, E3_t1_open) x horizons (5, 21, 63 td) x
     PIT liquidity floors (all, >=10M, >=25M THB/day) x eras (e1/e2) x year.
  2. Skew diagnostics (mean vs median, hit/neg rate, trimmed mean, p10/p90)
     and left-tail matched-date placebo (B=1000).
  3. Portfolio test: daily equal-weight PIT long basket WITH vs WITHOUT a 21td
     post-M&A exclusion veto (zero borrow cost, net of cost-model-v2 1x & 2x
     turnover costs for the excluded/re-entered names).

Run with the gold venv so pandas matches cost_panel.pkl:
  /home/tony/CascadeProjects/chaba/experiments/gold-thb-usd-causality/.venv/bin/python \
      experiments/trading-strategy-eval/ma_announcement_veto_eval.py

Outputs:
  docs/reports/trading-strategy-eval/ma-announcement-veto-<date>.json
  docs/reports/trading-strategy-eval/ma-announcement-veto-<date>.md
"""
from __future__ import annotations

import argparse
import json
import math
import pickle
from datetime import datetime, time
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_EVENTS = ROOT / "experiments" / "event-store" / "events" / "ma_announcement.jsonl"
DEFAULT_DATA_ROOT = Path("/home/tony/CascadeProjects/chaba/experiments/gold-thb-usd-causality/data")
DEFAULT_COST_PANEL = Path("/home/tony/CascadeProjects/chaba/data/cost-model-v2/cost_panel.pkl")
DEFAULT_OUT_DIR = ROOT / "docs" / "reports" / "trading-strategy-eval"

OPEN_CUT = time(10, 0)
CLOSE_CUT = time(16, 30)
FLAT_SIDE_BPS = 15.0
ERA_SPLIT = pd.Timestamp("2024-07-01")
LIQ_FLOORS = [("all", 0.0), ("ge10m", 10e6), ("ge25m", 25e6)]
HORIZONS = [5, 21, 63]
ENTRIES = ["E1_causal_open", "E2_t0_close", "E3_t1_open"]
VETO_DAYS = 21


def load_events(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line:
            rows.append(json.loads(line))
    return rows


def load_price_panel(csv_path: Path, is_bench: bool = False) -> pd.DataFrame | None:
    if not csv_path.exists():
        return None
    df = pd.read_csv(csv_path)
    if df.empty or "date" not in df.columns:
        return None
    df["date"] = pd.to_datetime(df["date"])
    df = df.sort_values("date").drop_duplicates("date", keep="last").reset_index(drop=True)
    for col in ("open", "high", "low", "close", "volume", "tr_close"):
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce")
    if is_bench:
        df["tr_close"] = df["close"]
    if "tr_close" not in df.columns:
        df["tr_close"] = df["close"]
    ratio = np.where((df["close"] > 0) & (df["tr_close"] > 0), df["tr_close"] / df["close"], np.nan)
    df["tr_open"] = np.where((df["open"] > 0) & np.isfinite(ratio), df["open"] * ratio, df["tr_close"])
    df["turnover"] = np.where((df["close"] > 0) & (df["volume"] >= 0), df["close"] * df["volume"], np.nan)
    df["med_turn_63"] = df["turnover"].shift(1).rolling(63, min_periods=20).median()
    df["date_idx"] = df["date"]
    return df.set_index("date_idx")


def lookup_cost_bps(cost_df: pd.DataFrame, ticker: str, entry_date: pd.Timestamp) -> tuple[float, bool]:
    if ticker not in cost_df.columns:
        return FLAT_SIDE_BPS, True
    col = cost_df[ticker].dropna()
    if col.empty:
        return FLAT_SIDE_BPS, True
    sub = col.loc[:entry_date]
    if sub.empty:
        return FLAT_SIDE_BPS, True
    val = float(sub.iloc[-1])
    if not np.isfinite(val) or val <= 0:
        return FLAT_SIDE_BPS, True
    return val, False


def determine_t0_and_e1(ev: dict[str, Any], dates: pd.DatetimeIndex) -> tuple[int, str, int, bool] | None:
    filed_str = (ev.get("meta") or {}).get("filed_at")
    ann_str = ev.get("ann_date")
    used_filed = False
    if filed_str:
        try:
            dt = datetime.fromisoformat(str(filed_str))
            fdate = pd.Timestamp(dt.date())
            ftime = dt.time()
            used_filed = True
        except ValueError:
            fdate = pd.Timestamp(ann_str)
            ftime = time(17, 0)
    elif ann_str:
        fdate = pd.Timestamp(ann_str)
        ftime = time(17, 0)
    else:
        return None

    pos = int(dates.searchsorted(fdate, side="left"))
    if pos >= len(dates):
        return None
    if dates[pos] == fdate:
        if ftime < OPEN_CUT:
            return pos, "tr_open", pos, used_filed
        if ftime < CLOSE_CUT:
            return pos, "tr_close", pos, used_filed
        nxt = pos + 1
        if nxt >= len(dates):
            return None
        return nxt, "tr_open", nxt, used_filed
    return pos, "tr_open", pos, used_filed


def _stats(vals: list[float]) -> dict[str, Any]:
    if not vals:
        return {
            "n": 0, "mean_pct": None, "median_pct": None, "trimmed_mean_pct": None,
            "pct_negative": None, "t_stat": None, "p10_pct": None, "p90_pct": None,
        }
    arr = np.asarray(vals, dtype=float)
    n = int(arr.size)
    mean = float(np.mean(arr))
    med = float(np.median(arr))
    pct_neg = float(np.mean(arr < 0.0))
    if n >= 10:
        lo, hi = np.quantile(arr, [0.05, 0.95])
        trimmed = float(np.mean(arr[(arr >= lo) & (arr <= hi)]))
    else:
        trimmed = mean
    if n >= 2:
        sd = float(np.std(arr, ddof=1))
        t = float(mean / (sd / math.sqrt(n))) if sd > 0 else 0.0
    else:
        t = None
    p10, p90 = np.quantile(arr, [0.10, 0.90])
    return {
        "n": n,
        "mean_pct": round(mean * 100.0, 3),
        "median_pct": round(med * 100.0, 3),
        "trimmed_mean_pct": round(trimmed * 100.0, 3),
        "pct_negative": round(pct_neg, 3),
        "t_stat": round(t, 2) if t is not None else None,
        "p10_pct": round(float(p10) * 100.0, 2),
        "p90_pct": round(float(p90) * 100.0, 2),
    }


def run_veto_basket_sim(
    stocks: dict[str, pd.DataFrame],
    bench: pd.DataFrame,
    veto_intervals: dict[str, list[tuple[pd.Timestamp, pd.Timestamp]]],
    cost_df: pd.DataFrame,
    start_date: pd.Timestamp,
    end_date: pd.Timestamp,
    liq_min: float = 0.0,
) -> dict[str, Any]:
    """Daily equal-weight PIT long basket WITH vs WITHOUT 21td post-M&A exclusion.

    Computes daily close-to-close TR returns across all eligible stocks (PIT live
    on day d, turnover floor liq_min). In the veto basket, any stock whose
    [veto_start, veto_end] contains d is excluded (zero borrow cost — long-only
    avoid-veto). Turnover cost of exiting on veto entry and re-entering on veto
    exit is charged using cost-model-v2 (1x and 2x one-way bps/side).
    """
    cal = bench.loc[start_date:end_date].index
    if len(cal) < 2:
        return {"error": "insufficient calendar"}

    # Build aligned close-to-close return & eligibility matrices
    tickers = sorted(stocks.keys())
    close_cols = {t: stocks[t]["tr_close"].reindex(cal) for t in tickers}
    close_df = pd.DataFrame(close_cols, index=cal)
    ret_df = close_df.pct_change(fill_method=None)
    # Scrub single-day extreme data artifacts (> 0.50 or < -0.50) conservatively
    ret_df = ret_df.where((ret_df > -0.50) & (ret_df < 0.50))

    if liq_min > 0:
        turn_cols = {t: stocks[t]["med_turn_63"].reindex(cal) for t in tickers}
        turn_df = pd.DataFrame(turn_cols, index=cal)
        elig_df = ret_df.notna() & (turn_df >= liq_min)
    else:
        elig_df = ret_df.notna()

    # Build veto mask: True means EXCLUDED from holding on day d (holding decided at d-1 close)
    veto_mask = pd.DataFrame(False, index=cal, columns=tickers)
    for t, ivs in veto_intervals.items():
        if t not in veto_mask.columns:
            continue
        for s_dt, e_dt in ivs:
            # First trading day after causal entry through s_dt + 21td
            veto_mask.loc[(cal >= s_dt) & (cal <= e_dt), t] = True

    # Apply veto at t-1 close for day t return (strictly causal)
    held_base = elig_df.copy()
    held_veto = elig_df & (~veto_mask.shift(1, fill_value=False))

    base_cnt = held_base.sum(axis=1)
    veto_cnt = held_veto.sum(axis=1)

    base_ret = (ret_df.where(held_base).sum(axis=1) / base_cnt.replace(0, np.nan)).fillna(0.0)
    veto_ret_gross = (ret_df.where(held_veto).sum(axis=1) / veto_cnt.replace(0, np.nan)).fillna(0.0)

    # Incremental veto turnover cost: names toggled in/out solely by the veto mask
    # Each toggle changes that stock's weight by 1 / N_veto (one-way trade).
    veto_applied = veto_mask.shift(1, fill_value=False) & elig_df
    prev_veto = veto_applied.shift(1, fill_value=False)
    toggled = veto_applied ^ prev_veto

    cost_series = pd.Series(0.0, index=cal)
    n_toggles = 0
    for d in cal[1:]:
        row_tog = toggled.loc[d]
        if not row_tog.any():
            continue
        denom = float(veto_cnt.loc[d])
        if denom <= 0:
            continue
        c_sum = 0.0
        for tk in row_tog.index[row_tog]:
            bps, _ = lookup_cost_bps(cost_df, tk, d)
            c_sum += (bps / 10000.0) / denom
            n_toggles += 1
        cost_series.loc[d] = c_sum

    veto_ret_v2_1x = veto_ret_gross - cost_series
    veto_ret_v2_2x = veto_ret_gross - 2.0 * cost_series

    def _summarize(r: pd.Series) -> dict[str, Any]:
        # Skip first bar (NaN pct_change)
        rs = r.iloc[1:].to_numpy(dtype=float)
        nav = np.cumprod(1.0 + rs)
        yrs = len(rs) / 252.0
        tot = float(nav[-1] - 1.0)
        cagr = float(nav[-1] ** (1.0 / yrs) - 1.0) if yrs > 0 and nav[-1] > 0 else 0.0
        sd = float(np.std(rs, ddof=1)) if rs.size >= 2 else 0.0
        sharpe = float(np.mean(rs) / sd * math.sqrt(252.0)) if sd > 0 else 0.0
        peaks = np.maximum.accumulate(nav)
        mdd = float(np.min(nav / peaks - 1.0))
        return {
            "total_ret_pct": round(tot * 100.0, 2),
            "cagr_pct": round(cagr * 100.0, 2),
            "sharpe": round(sharpe, 3),
            "max_dd_pct": round(mdd * 100.0, 2),
        }

    s_base = _summarize(base_ret)
    s_vg = _summarize(veto_ret_gross)
    s_v1 = _summarize(veto_ret_v2_1x)
    s_v2 = _summarize(veto_ret_v2_2x)
    avg_excl = float((base_cnt - veto_cnt).iloc[1:].mean())
    avg_base = float(base_cnt.iloc[1:].mean())

    return {
        "n_days": int(len(cal) - 1),
        "avg_base_names": round(avg_base, 1),
        "avg_vetoed_names": round(avg_excl, 2),
        "n_veto_toggles": n_toggles,
        "base": s_base,
        "veto_gross": s_vg,
        "veto_v2_1x": s_v1,
        "veto_v2_2x": s_v2,
        "delta_gross_pp": round(s_vg["total_ret_pct"] - s_base["total_ret_pct"], 2),
        "delta_v2_1x_pp": round(s_v1["total_ret_pct"] - s_base["total_ret_pct"], 2),
        "delta_v2_2x_pp": round(s_v2["total_ret_pct"] - s_base["total_ret_pct"], 2),
        "sharpe_delta_v2_1x": round(s_v1["sharpe"] - s_base["sharpe"], 3),
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--events", type=Path, default=DEFAULT_EVENTS)
    ap.add_argument("--data-root", type=Path, default=DEFAULT_DATA_ROOT)
    ap.add_argument("--cost-panel", type=Path, default=DEFAULT_COST_PANEL)
    ap.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR)
    ap.add_argument("--date", default="2026-12-29")
    ap.add_argument("--placebo-b", type=int, default=1000)
    args = ap.parse_args()

    events = load_events(args.events)
    bench = load_price_panel(args.data_root / "set_pit_stocks" / "SET.csv", is_bench=True)
    if bench is None:
        raise SystemExit("SET benchmark CSV not found")

    cost_df = pickle.load(open(args.cost_panel, "rb"))
    stock_dir = args.data_root / "set_pit_stocks_tr"
    stocks: dict[str, pd.DataFrame] = {}
    for p in sorted(stock_dir.glob("*.csv")):
        if p.stem.upper() == "SET":
            continue
        df = load_price_panel(p)
        if df is not None and not df.empty:
            stocks[p.stem.upper()] = df

    records: dict[tuple[str, int], list[dict[str, Any]]] = {}
    veto_intervals: dict[str, list[tuple[pd.Timestamp, pd.Timestamp]]] = {}
    coverage = {
        "total_events": len(events),
        "missing_ticker_panel": 0,
        "no_t0": 0,
        "used_filed_at": 0,
        "cost_fallback": 0,
        "truncated_h21": 0,
    }
    seen_missing_tickers: set[str] = set()

    for ev in events:
        tkr = str(ev.get("entity") or "").upper()
        df = stocks.get(tkr)
        if df is None:
            coverage["missing_ticker_panel"] += 1
            if tkr:
                seen_missing_tickers.add(tkr)
            continue
        dates = df.index
        t0_info = determine_t0_and_e1(ev, dates)
        if t0_info is None:
            coverage["no_t0"] += 1
            continue
        t0_pos, e1_field, e1_pos, used_filed = t0_info
        if used_filed:
            coverage["used_filed_at"] += 1

        # Record 21td post-M&A veto window starting at causal entry date
        v_start = dates[e1_pos]
        v_end = dates[min(e1_pos + VETO_DAYS, len(dates) - 1)]
        veto_intervals.setdefault(tkr, []).append((v_start, v_end))

        entry_map = {
            "E1_causal_open": (e1_pos, e1_field),
            "E2_t0_close": (t0_pos, "tr_close"),
            "E3_t1_open": (t0_pos + 1, "tr_open"),
        }
        for ename, (epos, efield) in entry_map.items():
            if epos >= len(dates):
                continue
            edate = dates[epos]
            epx = float(df.iloc[epos][efield])
            if not np.isfinite(epx) or epx <= 0 or edate not in bench.index:
                continue
            b_ref_col = "open" if efield == "tr_open" else "close"
            b_entry = float(bench.loc[edate, b_ref_col])
            if not np.isfinite(b_entry) or b_entry <= 0:
                b_entry = float(bench.loc[edate, "close"])
            cost_bps, is_fb = lookup_cost_bps(cost_df, tkr, edate)
            if ename == "E1_causal_open" and is_fb:
                coverage["cost_fallback"] += 1
            med_turn = float(df.iloc[epos]["med_turn_63"]) if np.isfinite(df.iloc[epos]["med_turn_63"]) else 0.0

            for h in HORIZONS:
                xpos = epos + h
                truncated = False
                if xpos >= len(dates):
                    xpos = len(dates) - 1
                    truncated = True
                    if xpos <= epos:
                        continue
                xdate = dates[xpos]
                xpx = float(df.iloc[xpos]["tr_close"])
                if not np.isfinite(xpx) or xpx <= 0 or xdate not in bench.index:
                    continue
                b_exit = float(bench.loc[xdate, "close"])
                gross = xpx / epx - 1.0
                b_ret = b_exit / b_entry - 1.0
                exc = gross - b_ret
                if truncated and ename == "E1_causal_open" and h == 21:
                    coverage["truncated_h21"] += 1
                records.setdefault((ename, h), []).append({
                    "ticker": tkr,
                    "entry_date": edate,
                    "exit_date": xdate,
                    "entry_field": efield,
                    "gross": gross,
                    "bench": b_ret,
                    "excess": exc,
                    "cost_bps_side": cost_bps,
                    "med_turn_63": med_turn,
                    "era": "e1" if edate < ERA_SPLIT else "e2",
                    "year": int(edate.year),
                })

    rng = np.random.default_rng(42)
    ticker_names = sorted(stocks.keys())

    # Precompute placebo candidate pools cleanly (per-event matched date)
    results: list[dict[str, Any]] = []
    for ename in ENTRIES:
        for h in HORIZONS:
            recs = records.get((ename, h), [])
            placebo_pools: list[np.ndarray] = []
            for r in recs:
                ed, xd, efield = r["entry_date"], r["exit_date"], r["entry_field"]
                cands = []
                for tk in ticker_names:
                    if tk == r["ticker"]:
                        continue
                    sdf = stocks[tk]
                    if ed not in sdf.index or xd not in sdf.index:
                        continue
                    sep = float(sdf.loc[ed, efield])
                    sxp = float(sdf.loc[xd, "tr_close"])
                    if np.isfinite(sep) and sep > 0 and np.isfinite(sxp) and sxp > 0:
                        cands.append((sxp / sep - 1.0) - r["bench"])
                placebo_pools.append(np.asarray(cands, dtype=float) if cands else np.asarray([0.0]))

            for liq_label, liq_min in LIQ_FLOORS:
                idxs = [i for i, r in enumerate(recs) if r["med_turn_63"] >= liq_min]
                sub = [recs[i] for i in idxs]
                if not sub:
                    continue
                p_means = np.zeros(args.placebo_b, dtype=float)
                for ii in idxs:
                    pool = placebo_pools[ii]
                    draws = rng.integers(0, pool.size, size=args.placebo_b)
                    p_means += pool[draws]
                p_means /= max(len(idxs), 1)

                exc_vals = [r["excess"] for r in sub]
                obs_mean = float(np.mean(exc_vals))
                # Left-tail placebo p-value (avoid-veto tests negative drift)
                p_left = float((np.sum(p_means <= obs_mean) + 1) / (args.placebo_b + 1))

                e1_vals = [r["excess"] for r in sub if r["era"] == "e1"]
                e2_vals = [r["excess"] for r in sub if r["era"] == "e2"]
                by_year: dict[str, dict[str, Any]] = {}
                for yr in sorted({r["year"] for r in sub}):
                    yvals = [r["excess"] for r in sub if r["year"] == yr]
                    by_year[str(yr)] = {
                        "n": len(yvals),
                        "mean_pct": round(float(np.mean(yvals)) * 100.0, 2),
                        "median_pct": round(float(np.median(yvals)) * 100.0, 2),
                    }

                st = _stats(exc_vals)
                st["era1_mean_pct"] = _stats(e1_vals)["mean_pct"]
                st["era1_median_pct"] = _stats(e1_vals)["median_pct"]
                st["era1_n"] = len(e1_vals)
                st["era2_mean_pct"] = _stats(e2_vals)["mean_pct"]
                st["era2_median_pct"] = _stats(e2_vals)["median_pct"]
                st["era2_n"] = len(e2_vals)
                st["by_year"] = by_year

                results.append({
                    "entry": ename,
                    "horizon": h,
                    "liq_floor": liq_label,
                    "n": len(sub),
                    "median_cost_bps_side": round(float(np.median([r["cost_bps_side"] for r in sub])), 2),
                    "placebo_mean_pct": round(float(np.mean(p_means)) * 100.0, 3),
                    "placebo_p_left": round(p_left, 4),
                    "gross_excess": st,
                })

    sim_start = pd.Timestamp("2022-01-04")
    sim_end = bench.index.max()
    basket_sims = {
        "all": run_veto_basket_sim(stocks, bench, veto_intervals, cost_df, sim_start, sim_end, liq_min=0.0),
        "ge10m": run_veto_basket_sim(stocks, bench, veto_intervals, cost_df, sim_start, sim_end, liq_min=10e6),
        "ge25m": run_veto_basket_sim(stocks, bench, veto_intervals, cost_df, sim_start, sim_end, liq_min=25e6),
    }

    def _row(en: str, h: int, liq: str) -> dict[str, Any] | None:
        return next((x for x in results if x["entry"] == en and x["horizon"] == h and x["liq_floor"] == liq), None)

    e1_21 = _row("E1_causal_open", 21, "all")
    e2_21 = _row("E2_t0_close", 21, "all")
    e1_10m = _row("E1_causal_open", 21, "ge10m")

    def _is_clean_veto(r: dict[str, Any] | None) -> bool:
        if not r:
            return False
        g = r["gross_excess"]
        return (
            (g["mean_pct"] or 999) < 0
            and (g["median_pct"] or 999) < 0
            and (g["era1_mean_pct"] or 999) < 0
            and (g["era2_mean_pct"] or 999) < 0
            and r["placebo_p_left"] < 0.05
        )

    b_all = basket_sims["all"]
    b_10m = basket_sims["ge10m"]
    if _is_clean_veto(e1_21) and _is_clean_veto(e2_21) and (b_all.get("delta_v2_1x_pp", -999) > 0):
        verdict = "pass"
        verdict_note = "Avoid-veto passes causal E1/E2 negative mean & median across both eras, left-tail placebo p<0.05, and net-positive basket delta (cost-v2 1x)."
    elif (
        e1_21 and (e1_21["gross_excess"]["mean_pct"] or 999) < 0
        and e1_21["placebo_p_left"] < 0.10
        and (b_all.get("delta_v2_1x_pp", -999) > 0 or b_10m.get("delta_v2_1x_pp", -999) > 0)
    ):
        verdict = "marginal"
        verdict_note = "Negative post-M&A drift present on E1/E2, but fails full strict veto bar (e.g. era consistency, median vs mean skew, p<0.05, or basket lift magnitude)."
    else:
        verdict = "dead"
        verdict_note = "Post-M&A announcement underperformance does NOT survive causal entry, matched-date left-tail placebo, and/or net-of-cost basket veto simulation."

    out_data = {
        "schema_version": "ma-announcement-veto-eval/v1",
        "date": args.date,
        "coverage": coverage,
        "missing_tickers_count": len(seen_missing_tickers),
        "missing_tickers_sample": sorted(seen_missing_tickers)[:30],
        "cost_panel_range": [str(cost_df.index.min().date()), str(cost_df.index.max().date())],
        "verdict": verdict,
        "verdict_note": verdict_note,
        "scored_variants_grid": len(ENTRIES) * len(HORIZONS),
        "results": results,
        "veto_basket_sims_h21": basket_sims,
    }

    args.out_dir.mkdir(parents=True, exist_ok=True)
    json_path = args.out_dir / f"ma-announcement-veto-{args.date}.json"
    md_path = args.out_dir / f"ma-announcement-veto-{args.date}.md"
    json_path.write_text(json.dumps(out_data, indent=2) + "\n", encoding="utf-8")

    lines = [
        f"# SET M&A Announcement — Causal Long-Book Avoid-Veto Evaluation ({args.date})",
        "",
        f"**Verdict:** `{verdict.upper()}` — {verdict_note}",
        "",
        "## Coverage",
        f"- Events loaded: **{coverage['total_events']}** (`meta.filed_at` present: {coverage['used_filed_at']})",
        f"- Missing PIT price panel: {coverage['missing_ticker_panel']} ({len(seen_missing_tickers)} unique tickers)",
        f"- No valid `t0`: {coverage['no_t0']} · Truncated H21 exits: {coverage['truncated_h21']} · Cost-panel fallbacks: {coverage['cost_fallback']}",
        f"- `cost_panel.pkl` range: `{out_data['cost_panel_range'][0]}` → `{out_data['cost_panel_range'][1]}` (bps/side)",
        "",
        "## Event-Level Forward Excess vs SET (Left-Tail Placebo B=" + str(args.placebo_b) + ")",
        "",
        "| Entry | H | Liq | n | Mean Exc | Med Exc | Trim5% | % Neg | t-stat | e1/e2 Mean | Placebo Mean | p (left) |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for r in results:
        g = r["gross_excess"]
        lines.append(
            f"| `{r['entry']}` | {r['horizon']}d | {r['liq_floor']} | {r['n']} | "
            f"**{g['mean_pct']:+.2f}%** | {g['median_pct']:+.2f}% | {g['trimmed_mean_pct']:+.2f}% | "
            f"{g['pct_negative']:.0%} | {g['t_stat']} | {g['era1_mean_pct']}% / {g['era2_mean_pct']}% | "
            f"{r['placebo_mean_pct']:+.2f}% | {r['placebo_p_left']:.4f} |"
        )
    lines += [
        "",
        "## Daily EW PIT Long Basket WITH vs WITHOUT 21td Post-M&A Avoid-Veto (zero borrow cost)",
        "",
        "| Liq | Avg Names (Vetoed) | Toggles | Base Ret (Sh) | Veto Gross (Sh) | Veto v2-1x (Sh) | Δ v2-1x | Δ v2-2x |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for liq, sim in basket_sims.items():
        if "error" in sim:
            continue
        lines.append(
            f"| `{liq}` | {sim['avg_base_names']} ({sim['avg_vetoed_names']}) | {sim['n_veto_toggles']} | "
            f"{sim['base']['total_ret_pct']:+.2f}% ({sim['base']['sharpe']:.3f}) | "
            f"{sim['veto_gross']['total_ret_pct']:+.2f}% ({sim['veto_gross']['sharpe']:.3f}) | "
            f"{sim['veto_v2_1x']['total_ret_pct']:+.2f}% ({sim['veto_v2_1x']['sharpe']:.3f}) | "
            f"{sim['delta_v2_1x_pp']:+.2f}pp | {sim['delta_v2_2x_pp']:+.2f}pp |"
        )
    lines += [
        "",
        "## Yearly Breakdown (E1_causal_open & E2_t0_close, H21, all)",
        "",
        "| Entry | Year | n | Mean Exc | Med Exc |",
        "|---|---|---|---|---|",
    ]
    for en in ("E1_causal_open", "E2_t0_close"):
        r = _row(en, 21, "all")
        if not r:
            continue
        for yr, ys in r["gross_excess"]["by_year"].items():
            lines.append(f"| `{en}` | {yr} | {ys['n']} | {ys['mean_pct']:+.2f}% | {ys['median_pct']:+.2f}% |")
    lines.append("")
    md_path.write_text("\n".join(lines), encoding="utf-8")

    print(f"VERDICT={verdict} — {verdict_note}")
    print(f"WROTE {md_path} and {json_path}")
    for ename in ENTRIES:
        for h in HORIZONS:
            r = _row(ename, h, "all")
            if r:
                g = r["gross_excess"]
                print(
                    f"  {ename:14s} H{h:<2d} n={r['n']:3d} mean={g['mean_pct']:+6.2f}% med={g['median_pct']:+6.2f}% "
                    f"neg={g['pct_negative']:.0%} t={g['t_stat']} e1={g['era1_mean_pct']} e2={g['era2_mean_pct']} "
                    f"p_left={r['placebo_p_left']:.4f}"
                )
    for liq, sim in basket_sims.items():
        if "error" not in sim:
            print(
                f"  BASKET {liq:5s}: base={sim['base']['total_ret_pct']:+.2f}% (sh={sim['base']['sharpe']:.3f}) "
                f"veto_v2_1x={sim['veto_v2_1x']['total_ret_pct']:+.2f}% (sh={sim['veto_v2_1x']['sharpe']:.3f}) "
                f"delta={sim['delta_v2_1x_pp']:+.2f}pp delta2x={sim['delta_v2_2x_pp']:+.2f}pp"
            )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
