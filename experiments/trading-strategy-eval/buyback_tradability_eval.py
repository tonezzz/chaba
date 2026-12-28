#!/usr/bin/env python3
"""buyback_tradability_eval.py — Causal execution, PIT liquidity, cost-model-v2,
and fixed-slot book evaluation for SET buyback announcements (event-taxonomy
class `buyback`, n=106, 2022-2026).

Run with the gold venv so pandas matches cost_panel.pkl:
  /home/tony/CascadeProjects/chaba/experiments/gold-thb-usd-causality/.venv/bin/python \
      experiments/trading-strategy-eval/buyback_tradability_eval.py

Outputs:
  docs/reports/trading-strategy-eval/buyback-tradability-<date>.json
  docs/reports/trading-strategy-eval/buyback-tradability-<date>.md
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
DEFAULT_EVENTS = ROOT / "experiments" / "event-store" / "events" / "buyback.jsonl"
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
COST_MODELS = ["gross", "flat15", "cost_v2", "cost_v2_x2"]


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
    """Return (one_way_bps, is_fallback). Uses exact or latest <= entry_date value."""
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
    """Return (t0_pos, e1_field, e1_pos, used_filed_at) on ticker's trading calendar."""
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

    # First trading day >= fdate
    pos = int(dates.searchsorted(fdate, side="left"))
    if pos >= len(dates):
        return None
    if dates[pos] == fdate:
        if ftime < OPEN_CUT:
            return pos, "tr_open", pos, used_filed
        if ftime < CLOSE_CUT:
            return pos, "tr_close", pos, used_filed
        # After market close -> next trading day open
        nxt = pos + 1
        if nxt >= len(dates):
            return None
        return nxt, "tr_open", nxt, used_filed
    # Non-trading day filing -> next trading day open
    return pos, "tr_open", pos, used_filed


def rt_cost_frac(one_way_bps: float, model: str) -> float:
    if model == "gross":
        return 0.0
    if model == "flat15":
        return 2.0 * FLAT_SIDE_BPS / 10000.0
    if model == "cost_v2":
        return 2.0 * one_way_bps / 10000.0
    if model == "cost_v2_x2":
        return 4.0 * one_way_bps / 10000.0
    raise ValueError(model)


def _stats(vals: list[float]) -> dict[str, Any]:
    if not vals:
        return {"n": 0, "mean_pct": None, "median_pct": None, "hit_rate": None, "t_stat": None}
    arr = np.asarray(vals, dtype=float)
    n = int(arr.size)
    mean = float(np.mean(arr))
    med = float(np.median(arr))
    hit = float(np.mean(arr > 0.0))
    if n >= 2:
        sd = float(np.std(arr, ddof=1))
        t = float(mean / (sd / math.sqrt(n))) if sd > 0 else 0.0
    else:
        t = None
    return {
        "n": n,
        "mean_pct": round(mean * 100.0, 3),
        "median_pct": round(med * 100.0, 3),
        "hit_rate": round(hit, 3),
        "t_stat": round(t, 2) if t is not None else None,
    }


def run_slot_book_sim(
    trades: list[dict[str, Any]],
    stocks: dict[str, pd.DataFrame],
    bench: pd.DataFrame,
    start_date: pd.Timestamp,
    end_date: pd.Timestamp,
    cost_model: str,
    max_slots: int = 10,
) -> dict[str, Any]:
    """Fixed-slot equal-weight book simulation (1/max_slots notional per slot, cash=0)."""
    cal = bench.loc[start_date:end_date].index
    if len(cal) < 2:
        return {"error": "insufficient calendar"}
    by_entry: dict[pd.Timestamp, list[dict[str, Any]]] = {}
    for tr in sorted(trades, key=lambda x: (x["entry_date"], x["ticker"])):
        by_entry.setdefault(tr["entry_date"], []).append(tr)

    slot_notional = 1.0 / max_slots
    active: list[dict[str, Any]] = []
    nav = 1.0
    nav_series: list[float] = []
    exp_series: list[float] = []
    taken = 0
    skipped = 0

    for d in cal:
        day_pnl = 0.0
        still_active: list[dict[str, Any]] = []
        # Update existing positions
        for pos in active:
            df = stocks[pos["ticker"]]
            if d in df.index:
                px = float(df.loc[d, "tr_close"])
                if np.isfinite(px) and px > 0 and pos["last_px"] > 0:
                    r = px / pos["last_px"] - 1.0
                    day_pnl += pos["weight"] * r
                    pos["weight"] *= (1.0 + r)
                    pos["last_px"] = px
            if d >= pos["exit_date"]:
                # Pay exit half-RT cost
                day_pnl -= pos["weight"] * (pos["rt_cost"] * 0.5)
            else:
                still_active.append(pos)
        active = still_active

        # Enter new positions for today
        for tr in by_entry.get(d, []):
            if len(active) >= max_slots:
                skipped += 1
                continue
            if any(p["ticker"] == tr["ticker"] for p in active):
                skipped += 1
                continue
            rt = rt_cost_frac(tr["cost_bps_side"], cost_model)
            # Entry cost + intraday open->close return for open-entry positions
            w = slot_notional * nav
            df = stocks[tr["ticker"]]
            close_today = float(df.loc[d, "tr_close"])
            entry_px = float(tr["entry_px"])
            day_pnl -= w * (rt * 0.5)
            if entry_px > 0 and np.isfinite(close_today) and close_today > 0 and tr["entry_field"] == "tr_open":
                r0 = close_today / entry_px - 1.0
                day_pnl += w * r0
                w *= (1.0 + r0)
            active.append({
                "ticker": tr["ticker"],
                "exit_date": tr["exit_date"],
                "last_px": close_today if np.isfinite(close_today) and close_today > 0 else entry_px,
                "weight": w,
                "rt_cost": rt,
            })
            taken += 1

        # Normalize daily portfolio return against prior NAV
        prev_nav = nav
        nav = prev_nav + day_pnl
        nav_series.append(nav)
        exp_series.append(sum(p["weight"] for p in active) / nav if nav > 0 else 0.0)

    nav_arr = np.asarray(nav_series, dtype=float)
    rets = np.diff(nav_arr) / nav_arr[:-1]
    n_days = len(cal)
    years = n_days / 252.0
    tot_ret = float(nav_arr[-1] - 1.0)
    cagr = float(nav_arr[-1] ** (1.0 / years) - 1.0) if years > 0 and nav_arr[-1] > 0 else 0.0
    sd = float(np.std(rets, ddof=1)) if rets.size >= 2 else 0.0
    sharpe = float(np.mean(rets) / sd * math.sqrt(252.0)) if sd > 0 else 0.0
    peaks = np.maximum.accumulate(nav_arr)
    max_dd = float(np.min(nav_arr / peaks - 1.0))

    bench_sub = bench.loc[cal, "close"].astype(float)
    bench_ret = float(bench_sub.iloc[-1] / bench_sub.iloc[0] - 1.0)

    return {
        "n_trades_taken": taken,
        "n_trades_skipped": skipped,
        "total_ret_pct": round(tot_ret * 100.0, 2),
        "bench_total_ret_pct": round(bench_ret * 100.0, 2),
        "excess_vs_set_pp": round((tot_ret - bench_ret) * 100.0, 2),
        "cagr_pct": round(cagr * 100.0, 2),
        "sharpe": round(sharpe, 3),
        "max_dd_pct": round(max_dd * 100.0, 2),
        "avg_exposure_pct": round(float(np.mean(exp_series)) * 100.0, 1),
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--events", type=Path, default=DEFAULT_EVENTS)
    ap.add_argument("--data-root", type=Path, default=DEFAULT_DATA_ROOT)
    ap.add_argument("--cost-panel", type=Path, default=DEFAULT_COST_PANEL)
    ap.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR)
    ap.add_argument("--date", default="2026-12-28")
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

    # Pre-index eligible event tickers per date for fast matched-date placebo
    ev_tickers_by_date: dict[pd.Timestamp, set[str]] = {}
    for ev in events:
        tkr = str(ev.get("entity") or "").upper()
        ad = ev.get("ann_date")
        if tkr and ad:
            ev_tickers_by_date.setdefault(pd.Timestamp(ad), set()).add(tkr)

    records: dict[tuple[str, int], list[dict[str, Any]]] = {}
    coverage = {"total_events": len(events), "missing_ticker_panel": 0, "no_t0": 0, "used_filed_at": 0, "cost_fallback": 0, "truncated": 0}
    seen_missing_tickers: set[str] = set()

    for ev in events:
        tkr = str(ev.get("entity") or "").upper()
        df = stocks.get(tkr)
        if df is None:
            coverage["missing_ticker_panel"] += 1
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
            if not np.isfinite(epx) or epx <= 0:
                continue
            if edate not in bench.index:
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
                    coverage["truncated"] += 1
                records.setdefault((ename, h), []).append({
                    "ticker": tkr,
                    "entry_date": edate,
                    "exit_date": xdate,
                    "entry_field": efield,
                    "entry_px": epx,
                    "exit_px": xpx,
                    "gross": gross,
                    "bench": b_ret,
                    "excess": exc,
                    "cost_bps_side": cost_bps,
                    "cost_fallback": is_fb,
                    "med_turn_63": med_turn,
                    "truncated": truncated,
                    "era": "e1" if edate < ERA_SPLIT else "e2",
                    "year": int(edate.year),
                })

    # Precompute matched-date placebo pools for each (entry, horizon)
    rng = np.random.default_rng(42)
    ticker_names = sorted(stocks.keys())

    results: list[dict[str, Any]] = []
    for ename in ENTRIES:
        for h in HORIZONS:
            recs = records.get((ename, h), [])
            # Build per-event placebo candidate returns once per (ename, h)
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
                sub = [r for r in recs if r["med_turn_63"] >= liq_min]
                idxs = [i for i, r in enumerate(recs) if r["med_turn_63"] >= liq_min]
                if not sub:
                    continue
                costs_bps = [r["cost_bps_side"] for r in sub]
                row: dict[str, Any] = {
                    "entry": ename,
                    "horizon": h,
                    "liq_floor": liq_label,
                    "n": len(sub),
                    "median_cost_bps_side": round(float(np.median(costs_bps)), 2),
                    "by_cost": {},
                }
                # Placebo mean distribution on gross excess (one draw per event)
                p_means = np.zeros(args.placebo_b, dtype=float)
                for ii in idxs:
                    pool = placebo_pools[ii]
                    draws = rng.integers(0, pool.size, size=args.placebo_b)
                    p_means += pool[draws]
                p_means /= max(len(idxs), 1)
                obs_gross_exc = float(np.mean([r["excess"] for r in sub]))
                row["placebo_gross_exc_mean_pct"] = round(float(np.mean(p_means)) * 100.0, 3)
                row["placebo_p_gross_exc"] = round(float((np.sum(p_means >= obs_gross_exc) + 1) / (args.placebo_b + 1)), 4)

                for cm in COST_MODELS:
                    net_exc = [r["excess"] - rt_cost_frac(r["cost_bps_side"], cm) for r in sub]
                    e1_vals = [r["excess"] - rt_cost_frac(r["cost_bps_side"], cm) for r in sub if r["era"] == "e1"]
                    e2_vals = [r["excess"] - rt_cost_frac(r["cost_bps_side"], cm) for r in sub if r["era"] == "e2"]
                    by_year: dict[str, float] = {}
                    for yr in sorted({r["year"] for r in sub}):
                        yvals = [r["excess"] - rt_cost_frac(r["cost_bps_side"], cm) for r in sub if r["year"] == yr]
                        by_year[str(yr)] = round(float(np.mean(yvals)) * 100.0, 2)
                    st = _stats(net_exc)
                    st["era1_mean_pct"] = _stats(e1_vals)["mean_pct"]
                    st["era2_mean_pct"] = _stats(e2_vals)["mean_pct"]
                    st["by_year_pct"] = by_year
                    row["by_cost"][cm] = st
                results.append(row)

    # Fixed-slot EW book sims (H21)
    sim_start = pd.Timestamp("2022-01-04")
    sim_end = bench.index.max()
    sims: dict[str, Any] = {}
    for ename in ("E1_causal_open", "E2_t0_close"):
        base_recs = records.get((ename, 21), [])
        for liq_label, liq_min in (("all", 0.0), ("ge10m", 10e6)):
            sub = [r for r in base_recs if r["med_turn_63"] >= liq_min]
            for cm in ("cost_v2", "cost_v2_x2"):
                key = f"{ename}_H21_{liq_label}_{cm}"
                sims[key] = run_slot_book_sim(sub, stocks, bench, sim_start, sim_end, cost_model=cm, max_slots=10)

    # Honest verdict determination per pre-specified rule
    def _row(en: str, h: int, liq: str) -> dict[str, Any] | None:
        return next((x for x in results if x["entry"] == en and x["horizon"] == h and x["liq_floor"] == liq), None)

    def _passes_full(en: str) -> bool:
        r_all = _row(en, 21, "all")
        r_10m = _row(en, 21, "ge10m")
        if not r_all or not r_10m:
            return False
        cv = r_all["by_cost"]["cost_v2"]
        c10 = r_10m["by_cost"]["cost_v2"]
        return (
            (cv["mean_pct"] or -999) > 0
            and (cv["era1_mean_pct"] or -999) > 0
            and (cv["era2_mean_pct"] or -999) > 0
            and r_all["placebo_p_gross_exc"] < 0.05
            and (c10["mean_pct"] or -999) > 0
        )

    e1_pass = _passes_full("E1_causal_open")
    e2_pass = _passes_full("E2_t0_close")
    e1_pos = ((_row("E1_causal_open", 21, "all") or {}).get("by_cost", {}).get("cost_v2", {}).get("mean_pct") or -999) > 0
    e2_pos = ((_row("E2_t0_close", 21, "all") or {}).get("by_cost", {}).get("cost_v2", {}).get("mean_pct") or -999) > 0

    if e2_pass or (e1_pass and e2_pos):
        verdict = "pass"
        verdict_note = "Executable post-announcement drift survives cost-model-v2 1x, both eras, placebo p<0.05, and >=10M THB/day liquidity floor."
    elif e1_pos or e2_pos:
        verdict = "marginal"
        verdict_note = "Positive net excess under cost-model-v2 1x on at least one executable entry, but fails full post-close / both-era / placebo / liquidity gate."
    else:
        verdict = "dead"
        verdict_note = "Both E1_causal_open and E2_t0_close collapse <= 0 net excess under cost-model-v2 1x — CAR lived in uncapturable pre-announcement jump."

    out_data = {
        "schema_version": "buyback-tradability-eval/v1",
        "date": args.date,
        "coverage": coverage,
        "missing_tickers": sorted(seen_missing_tickers),
        "cost_panel_range": [str(cost_df.index.min().date()), str(cost_df.index.max().date())],
        "verdict": verdict,
        "verdict_note": verdict_note,
        "scored_variants_grid": len(ENTRIES) * len(HORIZONS),
        "results": results,
        "book_sims_h21": sims,
    }

    args.out_dir.mkdir(parents=True, exist_ok=True)
    json_path = args.out_dir / f"buyback-tradability-{args.date}.json"
    md_path = args.out_dir / f"buyback-tradability-{args.date}.md"
    json_path.write_text(json.dumps(out_data, indent=2) + "\n", encoding="utf-8")

    lines = [
        f"# SET Buyback Announcement — Causal Cost & Tradability Evaluation ({args.date})",
        "",
        f"**Verdict:** `{verdict.upper()}` — {verdict_note}",
        "",
        "## Coverage",
        f"- Events loaded: **{coverage['total_events']}** (`meta.filed_at` present: {coverage['used_filed_at']})",
        f"- Missing PIT price panel: {coverage['missing_ticker_panel']} ({', '.join(sorted(seen_missing_tickers)) or 'none'})",
        f"- No valid `t0`: {coverage['no_t0']} · Truncated H21 exits: {coverage['truncated']} · Cost-panel fallbacks: {coverage['cost_fallback']}",
        f"- `cost_panel.pkl` range: `{out_data['cost_panel_range'][0]}` → `{out_data['cost_panel_range'][1]}` (bps/side, fallback 15 bps/side)",
        "",
        "## Event-Level Net Excess vs SET (all / ≥10M / ≥25M THB/day)",
        "",
        "| Entry | H | Liq | n | Med bps/side | Gross Exc | flat15 | cost-v2 (1x) | cost-v2 (2x) | e1/e2 (v2 1x) | Placebo p |",
        "|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for r in results:
        g = r["by_cost"]["gross"]["mean_pct"]
        f15 = r["by_cost"]["flat15"]["mean_pct"]
        v1 = r["by_cost"]["cost_v2"]
        v2 = r["by_cost"]["cost_v2_x2"]["mean_pct"]
        lines.append(
            f"| `{r['entry']}` | {r['horizon']}d | {r['liq_floor']} | {r['n']} | {r['median_cost_bps_side']:.1f} | "
            f"{g:+.2f}% | {f15:+.2f}% | **{v1['mean_pct']:+.2f}%** (t={v1['t_stat']}, hit={v1['hit_rate']:.0%}) | "
            f"{v2:+.2f}% | {v1['era1_mean_pct']}% / {v1['era2_mean_pct']}% | {r['placebo_p_gross_exc']:.4f} |"
        )
    lines += [
        "",
        "## Fixed-Slot Book Simulation (H21, max 10 slots, 10%/trade, cash=0)",
        "",
        "| Variant | Taken/Skipped | Total Ret | SET B&H | Excess | CAGR | Sharpe | MaxDD | Avg Exp |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for k, sm in sims.items():
        lines.append(
            f"| `{k}` | {sm['n_trades_taken']}/{sm['n_trades_skipped']} | {sm['total_ret_pct']:+.2f}% | "
            f"{sm['bench_total_ret_pct']:+.2f}% | {sm['excess_vs_set_pp']:+.2f}pp | {sm['cagr_pct']:+.2f}% | "
            f"{sm['sharpe']:.3f} | {sm['max_dd_pct']:.2f}% | {sm['avg_exposure_pct']:.1f}% |"
        )
    lines.append("")
    md_path.write_text("\n".join(lines), encoding="utf-8")

    print(f"VERDICT={verdict} — {verdict_note}")
    print(f"WROTE {md_path} and {json_path}")
    for ename in ENTRIES:
        for h in HORIZONS:
            r = _row(ename, h, "all")
            if r:
                v1 = r["by_cost"]["cost_v2"]
                print(
                    f"  {ename:14s} H{h:<2d} n={r['n']:2d} med_bps={r['median_cost_bps_side']:4.1f} "
                    f"gross={r['by_cost']['gross']['mean_pct']:+6.2f}% "
                    f"v2={v1['mean_pct']:+6.2f}% (e1={v1['era1_mean_pct']}, e2={v1['era2_mean_pct']}, t={v1['t_stat']}) "
                    f"v2x2={r['by_cost']['cost_v2_x2']['mean_pct']:+6.2f}% p={r['placebo_p_gross_exc']:.4f}"
                )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
