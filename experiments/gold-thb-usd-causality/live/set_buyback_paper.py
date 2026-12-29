#!/usr/bin/env python3
"""SET share-buyback announcement drift — forward paper ledger.

Follows buyback_tradability_eval.py (TRL stage-3 marginal 2026-12-28,
docs/reports/trading-strategy-eval/buyback-tradability-2026-12-28.md):
  - Events: experiments/event-store/events/buyback.jsonl + optional live
    events appended to <out-dir>/buyback_live_events.jsonl (30d per-ticker
    dedup, keeping earliest filing inside each cluster).
  - Entry: E2_t0_close (default, post-announcement close so drift is
    separated from the announcement-day gap) or E1_causal_open (ICT
    meta.filed_at: <10:00 -> t0 tr_open, 10:00-16:30 -> t0 tr_close,
    >=16:30 or non-trading day -> next trading day tr_open).
  - Holding: H21 trading days (fixed exit on entry_pos + 21).
  - Book: fixed 10-slot equal-weight daily MTM ledger (1/10 notional per
    slot, cash=0, no duplicate ticker in active book).
  - Costs: cost-model-v2 per-name bps/side panel (fallback 15 bps/side),
    charged half round-trip on entry and half round-trip on exit.
  - Liquidity filters: optional --liq-min and --liq-max (in M THB/day,
    trailing-63d median daily turnover shifted 1td to stay PIT-clean).

Outputs (matching set_lowvol_paper / set_52whigh_paper conventions):
  <out-dir>/ledger_<tag>_buyback.csv
  <out-dir>/summary_<tag>_buyback.json
  <out-dir>/trades_<tag>_buyback.json

Run (with the gold venv so pandas matches cost_panel.pkl):
  /home/tony/CascadeProjects/chaba/experiments/gold-thb-usd-causality/.venv/bin/python \
      experiments/gold-thb-usd-causality/live/set_buyback_paper.py \
      --from 2026-12-28 --tag oos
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

ROOT = Path(__file__).resolve().parents[1]       # gold-thb-usd-causality
REPO = ROOT.parents[1]                           # chaba
DEFAULT_EVENTS = REPO / "experiments" / "event-store" / "events" / "buyback.jsonl"
DEFAULT_DATA_ROOT = Path("/home/tony/CascadeProjects/chaba/experiments/gold-thb-usd-causality/data")
DEFAULT_COST_PANEL = Path("/home/tony/CascadeProjects/chaba/data/cost-model-v2/cost_panel.pkl")
DEFAULT_WATCH_EVENTS = Path.home() / "gold-eval" / "forecast" / "buyback_live" / "events.jsonl"
OUT_DEFAULT = Path.home() / "set-eval" / "paper"

OPEN_CUT = time(10, 0)
CLOSE_CUT = time(16, 30)
FLAT_SIDE_BPS = 15.0
HOLD_DAYS = 21
MAX_SLOTS = 10
DEDUP_DAYS = 30
SCORE_NAME = "buyback"


def load_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    rows: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line:
            rows.append(json.loads(line))
    return rows


def normalize_watch_event(rec: dict[str, Any]) -> dict[str, Any] | None:
    """Normalize a buyback-watch JSONL row to the standard event-store shape.

    Accepts only type=='buyback' with non-empty ticker and YYYY-MM-DD event_date.
    Maps anchor=='next' to 17:00 ICT (after close -> next trading day in
    determine_t0_and_e1) and anything else to 09:00 ICT (pre-open same day).
    """
    if str(rec.get("type") or "").strip().lower() != "buyback":
        return None
    ticker = str(rec.get("ticker") or "").strip().upper()
    event_date = str(rec.get("event_date") or "").strip()[:10]
    if not ticker or len(event_date) != 10:
        return None
    try:
        datetime.strptime(event_date, "%Y-%m-%d")
    except ValueError:
        return None
    anchor = str(rec.get("anchor") or "same").strip().lower()
    filed_at = f"{event_date}T17:00:00+07:00" if anchor == "next" else f"{event_date}T09:00:00+07:00"
    return {
        "class": "buyback",
        "entity": ticker,
        "ann_date": event_date,
        "source": "buyback-watch",
        "title": str(rec.get("title") or ""),
        "meta": {"filed_at": filed_at, "anchor": anchor},
    }


def load_and_dedup_events(
    base_path: Path,
    live_path: Path,
    watch_path: Path | None = None,
    gap_days: int = DEDUP_DAYS,
) -> tuple[list[dict[str, Any]], int]:
    """Combine base + optional live + optional buyback-watch events and dedup per ticker."""
    watch_rows = [
        ev for ev in (normalize_watch_event(r) for r in load_jsonl(watch_path))
        if ev is not None
    ] if watch_path is not None else []
    combined = load_jsonl(base_path) + load_jsonl(live_path) + watch_rows

    def _key(ev: dict[str, Any]) -> tuple[str, str]:
        meta = ev.get("meta") or {}
        ts = str(meta.get("filed_at") or ev.get("ann_date") or "")
        return (str(ev.get("entity") or "").upper(), ts)

    combined.sort(key=_key)
    kept: list[dict[str, Any]] = []
    last_by_tkr: dict[str, pd.Timestamp] = {}
    for ev in combined:
        tkr = str(ev.get("entity") or "").upper()
        ad = ev.get("ann_date")
        if not tkr or not ad:
            continue
        dt = pd.Timestamp(ad)
        prev = last_by_tkr.get(tkr)
        if prev is not None and (dt - prev).days < gap_days:
            continue
        kept.append(ev)
        last_by_tkr[tkr] = dt
    return kept, len(watch_rows)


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


def lookup_cost_bps(cost_df: pd.DataFrame | None, ticker: str, entry_date: pd.Timestamp) -> tuple[float, bool]:
    if cost_df is None or ticker not in cost_df.columns:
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


def determine_t0_and_e1(ev: dict[str, Any], dates: pd.DatetimeIndex) -> tuple[int, str, int] | None:
    filed_str = (ev.get("meta") or {}).get("filed_at")
    ann_str = ev.get("ann_date")
    if filed_str:
        try:
            dt = datetime.fromisoformat(str(filed_str))
            fdate = pd.Timestamp(dt.date())
            ftime = dt.time()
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
            return pos, "tr_open", pos
        if ftime < CLOSE_CUT:
            return pos, "tr_close", pos
        nxt = pos + 1
        if nxt >= len(dates):
            return None
        return nxt, "tr_open", nxt
    return pos, "tr_open", pos


def build_candidate_trades(
    events: list[dict[str, Any]],
    stocks: dict[str, pd.DataFrame],
    cost_df: pd.DataFrame | None,
    start_ts: pd.Timestamp,
    end_ts: pd.Timestamp,
    entry_mode: str,
    hold_days: int,
    liq_min_m: float | None,
    liq_max_m: float | None,
) -> list[dict[str, Any]]:
    trades: list[dict[str, Any]] = []
    for ev in events:
        tkr = str(ev.get("entity") or "").upper()
        df = stocks.get(tkr)
        if df is None:
            continue
        dates = df.index
        t0_info = determine_t0_and_e1(ev, dates)
        if t0_info is None:
            continue
        t0_pos, e1_field, e1_pos = t0_info
        if entry_mode == "E1_causal_open":
            epos, efield = e1_pos, e1_field
        elif entry_mode == "E2_t0_close":
            epos, efield = t0_pos, "tr_close"
        else:
            raise ValueError(f"Unsupported entry mode: {entry_mode}")

        edate = dates[epos]
        if edate < start_ts or edate > end_ts:
            continue
        epx = float(df.iloc[epos][efield])
        if not np.isfinite(epx) or epx <= 0:
            continue
        med_turn = float(df.iloc[epos]["med_turn_63"]) if np.isfinite(df.iloc[epos]["med_turn_63"]) else 0.0
        if liq_min_m is not None and med_turn < liq_min_m * 1e6:
            continue
        if liq_max_m is not None and med_turn >= liq_max_m * 1e6:
            continue
        xpos = epos + hold_days
        target_exit = dates[xpos] if xpos < len(dates) else None
        cost_bps, is_fb = lookup_cost_bps(cost_df, tkr, edate)
        trades.append({
            "ticker": tkr,
            "ann_date": str(ev.get("ann_date")),
            "entry_date": edate,
            "entry_field": efield,
            "entry_px": epx,
            "exit_date": target_exit,  # None means still open (hold_days not reached yet)
            "cost_bps_side": cost_bps,
            "cost_fallback": is_fb,
            "med_turn_63_m": round(med_turn / 1e6, 2),
        })
    trades.sort(key=lambda x: (x["entry_date"], x["ticker"]))
    return trades


def simulate_paper_book(
    trades: list[dict[str, Any]],
    stocks: dict[str, pd.DataFrame],
    bench: pd.DataFrame,
    start_ts: pd.Timestamp,
    end_ts: pd.Timestamp,
    max_slots: int = MAX_SLOTS,
    cost_scale: float = 1.0,
) -> tuple[pd.DataFrame, list[dict[str, Any]], dict[str, Any]]:
    cal = bench.loc[start_ts:end_ts].index
    if len(cal) == 0:
        return pd.DataFrame(), [], {"n_days": 0, "note": "no calendar rows >= --from yet"}

    by_entry: dict[pd.Timestamp, list[dict[str, Any]]] = {}
    for tr in trades:
        by_entry.setdefault(tr["entry_date"], []).append(tr)

    slot_notional = 1.0 / max_slots
    active: list[dict[str, Any]] = []
    closed_trades: list[dict[str, Any]] = []
    taken = 0
    skipped = 0
    nav = 1.0
    bench0 = float(bench.loc[cal[0], "close"])
    rows: list[dict[str, Any]] = []

    for d in cal:
        day_pnl = 0.0
        still_active: list[dict[str, Any]] = []
        for pos in active:
            df = stocks[pos["ticker"]]
            if d in df.index:
                px = float(df.loc[d, "tr_close"])
                if np.isfinite(px) and px > 0 and pos["last_px"] > 0:
                    r = px / pos["last_px"] - 1.0
                    day_pnl += pos["weight"] * r
                    pos["weight"] *= (1.0 + r)
                    pos["last_px"] = px
            if pos["exit_date"] is not None and d >= pos["exit_date"]:
                exit_cost = pos["weight"] * (pos["side_cost"])
                day_pnl -= exit_cost
                gross_ret = pos["last_px"] / pos["entry_px"] - 1.0
                net_ret = gross_ret - 2.0 * pos["side_cost"]
                closed_trades.append({
                    "ticker": pos["ticker"],
                    "ann_date": pos["ann_date"],
                    "entry_date": str(pos["entry_date"].date()),
                    "exit_date": str(d.date()),
                    "entry_px": round(pos["entry_px"], 4),
                    "exit_px": round(pos["last_px"], 4),
                    "cost_bps_side": round(pos["cost_bps_side"], 2),
                    "gross_ret_pct": round(gross_ret * 100.0, 2),
                    "net_ret_pct": round(net_ret * 100.0, 2),
                    "status": "closed",
                })
            else:
                still_active.append(pos)
        active = still_active

        for tr in by_entry.get(d, []):
            if len(active) >= max_slots or any(p["ticker"] == tr["ticker"] for p in active):
                skipped += 1
                continue
            side_cost = (tr["cost_bps_side"] / 10000.0) * cost_scale
            w = slot_notional * nav
            df = stocks[tr["ticker"]]
            close_today = float(df.loc[d, "tr_close"]) if d in df.index else tr["entry_px"]
            day_pnl -= w * side_cost
            if tr["entry_field"] == "tr_open" and tr["entry_px"] > 0 and np.isfinite(close_today) and close_today > 0:
                r0 = close_today / tr["entry_px"] - 1.0
                day_pnl += w * r0
                w *= (1.0 + r0)
            active.append({
                "ticker": tr["ticker"],
                "ann_date": tr["ann_date"],
                "entry_date": tr["entry_date"],
                "entry_px": tr["entry_px"],
                "exit_date": tr["exit_date"],
                "last_px": close_today if np.isfinite(close_today) and close_today > 0 else tr["entry_px"],
                "weight": w,
                "side_cost": side_cost,
                "cost_bps_side": tr["cost_bps_side"],
            })
            taken += 1

        nav = nav + day_pnl
        b_eq = float(bench.loc[d, "close"]) / bench0 if bench0 > 0 else 1.0
        exp_pct = (sum(p["weight"] for p in active) / nav * 100.0) if nav > 0 else 0.0
        rows.append({
            "date": str(d.date()),
            "eq": round(nav, 6),
            "bench_eq": round(b_eq, 6),
            "n_hold": len(active),
            "exposure_pct": round(exp_pct, 2),
            "holdings": ",".join(sorted(p["ticker"] for p in active)),
        })

    led = pd.DataFrame(rows)
    open_trades = [
        {
            "ticker": p["ticker"],
            "ann_date": p["ann_date"],
            "entry_date": str(p["entry_date"].date()),
            "exit_date": str(p["exit_date"].date()) if p["exit_date"] is not None else None,
            "entry_px": round(p["entry_px"], 4),
            "mark_px": round(p["last_px"], 4),
            "cost_bps_side": round(p["cost_bps_side"], 2),
            "mtm_gross_ret_pct": round((p["last_px"] / p["entry_px"] - 1.0) * 100.0, 2) if p["entry_px"] > 0 else 0.0,
            "status": "open",
        }
        for p in active
    ]
    all_trades = closed_trades + open_trades

    eqs = led["eq"].astype(float)
    beqs = led["bench_eq"].astype(float)
    tot_ret = float(eqs.iloc[-1] - 1.0)
    bench_ret = float(beqs.iloc[-1] - 1.0)
    dr = eqs.pct_change().dropna()
    sharpe = round(float(dr.mean() / dr.std(ddof=1) * math.sqrt(252.0)), 2) if len(dr) >= 3 and dr.std(ddof=1) > 0 else None
    yrs = (pd.Timestamp(led["date"].iloc[-1]) - pd.Timestamp(led["date"].iloc[0])).days / 365.25
    cagr = round(((1.0 + tot_ret) ** (1.0 / yrs) - 1.0) * 100.0, 2) if yrs > 0.02 and tot_ret > -1.0 else None
    maxdd = round(float((eqs / eqs.cummax() - 1.0).min()) * 100.0, 2)
    win_rate = (
        round(sum(1 for t in closed_trades if t["net_ret_pct"] > 0) / len(closed_trades), 3)
        if closed_trades else None
    )
    meta = {
        "n_days": len(led),
        "n_trades_taken": taken,
        "n_trades_skipped": skipped,
        "n_closed": len(closed_trades),
        "n_open": len(open_trades),
        "win_rate": win_rate,
        "total_ret_pct": round(tot_ret * 100.0, 2),
        "cagr_pct": cagr,
        "sharpe": sharpe,
        "maxdd_pct": maxdd,
        "bench_ret_pct": round(bench_ret * 100.0, 2),
        "excess_pp": round((tot_ret - bench_ret) * 100.0, 2),
        "avg_exposure_pct": round(float(led["exposure_pct"].mean()), 2),
        "final_holdings": led["holdings"].iloc[-1],
        "window": [led["date"].iloc[0], led["date"].iloc[-1]],
    }
    return led, all_trades, meta


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--events", type=Path, default=DEFAULT_EVENTS)
    ap.add_argument("--live-events", type=Path, default=None,
                    help="Optional live JSONL events file (defaults to <out-dir>/buyback_live_events.jsonl)")
    ap.add_argument("--watch-events", type=Path, default=DEFAULT_WATCH_EVENTS,
                    help="Optional buyback-watch JSONL stream (defaults to ~/gold-eval/forecast/buyback_live/events.jsonl)")
    ap.add_argument("--data-root", type=Path, default=DEFAULT_DATA_ROOT)
    ap.add_argument("--cost-panel", type=Path, default=DEFAULT_COST_PANEL)
    ap.add_argument("--from", dest="start", default="2026-12-28")
    ap.add_argument("--to", dest="end", default=None)
    ap.add_argument("--entry", choices=["E2_t0_close", "E1_causal_open"], default="E2_t0_close")
    ap.add_argument("--hold-days", type=int, default=HOLD_DAYS)
    ap.add_argument("--max-slots", type=int, default=MAX_SLOTS)
    ap.add_argument("--liq-min", type=float, default=None, help="Min trailing-63d median turnover (M THB/day)")
    ap.add_argument("--liq-max", type=float, default=None, help="Exclusive max trailing-63d median turnover (M THB/day)")
    ap.add_argument("--cost-scale", type=float, default=1.0)
    ap.add_argument("--tag", default="oos")
    ap.add_argument("--out-dir", type=Path, default=OUT_DEFAULT)
    args = ap.parse_args()

    out_dir = args.out_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    live_events_path = args.live_events or (out_dir / "buyback_live_events.jsonl")

    bench = load_price_panel(args.data_root / "set_pit_stocks" / "SET.csv", is_bench=True)
    if bench is None:
        raise SystemExit(f"SET benchmark CSV not found under {args.data_root}")
    cost_df = pickle.load(open(args.cost_panel, "rb")) if args.cost_panel.exists() else None

    events, n_watch_buybacks = load_and_dedup_events(
        args.events, live_events_path, watch_path=args.watch_events
    )
    needed_tickers = sorted({str(e.get("entity") or "").upper() for e in events if e.get("entity")})
    stock_dir = args.data_root / "set_pit_stocks_tr"
    stocks: dict[str, pd.DataFrame] = {}
    for t in needed_tickers:
        df = load_price_panel(stock_dir / f"{t}.csv")
        if df is not None and not df.empty:
            stocks[t] = df

    start_ts = pd.Timestamp(args.start)
    end_ts = pd.Timestamp(args.end) if args.end else bench.index.max()
    # Keep paper window anchored at start_ts even when bench ends earlier (e.g. weekend/holiday)
    if end_ts < start_ts:
        end_ts = bench.index.max()

    trades = build_candidate_trades(
        events=events,
        stocks=stocks,
        cost_df=cost_df,
        start_ts=start_ts,
        end_ts=end_ts,
        entry_mode=args.entry,
        hold_days=args.hold_days,
        liq_min_m=args.liq_min,
        liq_max_m=args.liq_max,
    )
    led, trade_rows, meta = simulate_paper_book(
        trades=trades,
        stocks=stocks,
        bench=bench,
        start_ts=start_ts,
        end_ts=end_ts,
        max_slots=args.max_slots,
        cost_scale=args.cost_scale,
    )

    if not led.empty:
        led.to_csv(out_dir / f"ledger_{args.tag}_{SCORE_NAME}.csv", index=False)
    else:
        pd.DataFrame(columns=["date", "eq", "bench_eq", "n_hold", "exposure_pct", "holdings"]).to_csv(
            out_dir / f"ledger_{args.tag}_{SCORE_NAME}.csv", index=False
        )

    summary = {
        "strategy": "set-buyback-announcement",
        "score": SCORE_NAME,
        "tag": args.tag,
        "entry": args.entry,
        "hold_days": args.hold_days,
        "max_slots": args.max_slots,
        "cost_model": f"cost-model-v2 x{args.cost_scale:g}" if cost_df is not None else "flat-15bps-side",
        "liq_min_m_thb": args.liq_min,
        "liq_max_m_thb": args.liq_max,
        "start": args.start,
        "end": str(end_ts.date()),
        "watch_events_path": str(args.watch_events),
        "n_watch_buybacks": n_watch_buybacks,
        "n_events_total_dedup": len(events),
        "n_events_in_window": len(trades),
        "paper_only": True,
        "parent_eval": "docs/reports/trading-strategy-eval/buyback-tradability-2026-12-28.md",
        "kill_bar": "kill if net excess vs SET <= -5pp after >=63 trading days / >=20 closed trades or live cost-v2 > 2x assumed",
        **meta,
    }
    (out_dir / f"summary_{args.tag}_{SCORE_NAME}.json").write_text(
        json.dumps(summary, indent=2) + "\n", encoding="utf-8"
    )
    (out_dir / f"trades_{args.tag}_{SCORE_NAME}.json").write_text(
        json.dumps({"tag": args.tag, "trades": trade_rows}, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
