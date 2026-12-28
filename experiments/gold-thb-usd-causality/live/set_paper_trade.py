#!/usr/bin/env python3
"""SET paper-trade ledger — OPS-2222 MAI dual-momentum OOS tracker.

Instrument: MAI index spot (data/mai.csv — siamchart EOD via
thai-assets-lab). Not directly tradable; this ledger tracks signal
quality only. Execution mapping (MAI ETF / constituents) is a later
decision if OOS evidence holds.

Strategy: D_dual_mom — the only positive-Sharpe variant in
set_backtest.py's first pass (10y: +49.5%/sharpe 0.50 on MAI;
full history underperformed buy-hold, hence OOS evidence required):

  enter LONG when mom6m(mai) > 0 AND mom6m(usd_thb) < 0
  exit  LONG when mai close < SMA200(mai)
  cost  0.15% per side (ETF-like friction, same as backtest)

Opt-in variant --entry-sma-gate (registered candidate
mai-dual-momentum-sma200-entry, card
edge-exhaust-mai-dual-mom-px-sma200-entr-afaf99): FLAT->BUY
additionally requires px >= SMA200. This is a DIFFERENT strategy —
the canonical rule has no entry SMA gate (50/54 canonical entries
occur below sma200). Default off; the live rule is unchanged.

Timing convention: signal computed at close of day d -> position is
earned from day d+1's close-to-close return (same as set_backtest.py
simulate(): held[i] = target[i-1]). Entry/exit P&L measured
close(signal day) -> close(signal day), net of 2x cost.

Position always starts FLAT at --from (fresh-window convention, same
as live/paper_trade.py). Indicators are computed on the FULL history
before --from so warmup is honest.

Run:  .venv/bin/python live/set_paper_trade.py --from 2015-06-01 --tag insample
      .venv/bin/python live/set_paper_trade.py --from 2026-12-12 --tag oos
"""
import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

LAB = Path(__file__).resolve().parent.parent / "data"
OUT = Path.home() / "set-eval" / "paper"
COST = 0.0015          # per side, matches set_backtest.py
MOM_N = 126            # ~6m
SMA_N = 200


def load():
    mai = pd.read_csv(LAB / "mai.csv", parse_dates=["date"]
                      ).set_index("date")["close"].astype(float).sort_index()
    thb = pd.read_csv(LAB / "usd_thb.csv", parse_dates=["date"]
                      ).set_index("date")["close"].astype(float).sort_index()
    df = pd.DataFrame(index=mai.index)
    df["px"] = mai
    df["sma200"] = mai.rolling(SMA_N).mean()
    df["mom6m"] = mai.pct_change(MOM_N)
    t = thb.reindex(df.index, method="ffill")
    df["thb"] = t
    df["thb_mom6m"] = t.pct_change(MOM_N)
    return df.dropna(subset=["mom6m"])


def load_sentiment(index):
    """SET news sentiment (GDELT hist) aligned to the trading calendar.

    Same convention as research/sentiment_overlay_eval.py: rows with
    n_headlines==0 are MISSING (masked before ffill), the series is
    ffilled then shifted(1) — a sentiment reading dated T is usable for
    T+1 decisions only.
    """
    p = LAB / "news_sentiment_set_hist.csv"
    if not p.exists():
        return pd.Series(np.nan, index=index, name="sent")
    s = pd.read_csv(p, parse_dates=["date"]).set_index("date")
    s = s[s["n_headlines"].fillna(0) > 0]["score"].astype(float)
    s = s[~s.index.duplicated(keep="last")].sort_index()
    return s.reindex(index, method="ffill").shift(1).rename("sent")


def _f(v):
    return "" if v is None or (isinstance(v, float) and np.isnan(v)) \
        else round(float(v), 4)


def run(df, start, end=None, mtf_gate=None, mtf_sell_max=None,
        entry_sma_gate=False, sent_gate=False):
    start_ts = pd.Timestamp(start)
    end_ts = pd.Timestamp(end) if end else None
    rows, trades = [], []
    pos = "FLAT"
    entry_px = entry_date = None
    equity = 1.0
    prev_px = None
    for d, r in df.iterrows():
        if end_ts is not None and d > end_ts:
            break
        px = float(r["px"])
        if prev_px is not None and pos == "LONG":
            equity *= px / prev_px
        if d < start_ts:
            prev_px = px
            continue
        action = ""
        mom6, thb6, sma = r["mom6m"], r["thb_mom6m"], r["sma200"]
        ms = r.get("mtf_score")
        ms = None if (ms is None or (isinstance(ms, float) and np.isnan(ms))) \
            else float(ms)
        if pos == "FLAT":
            sent = r.get("sent")
            sent_ok = (not sent_gate) or pd.isna(sent) or sent >= 0
            buy_ok = not (np.isnan(mom6) or np.isnan(thb6) or np.isnan(sma)) \
                and mom6 > 0 and thb6 < 0 \
                and (not entry_sma_gate or px >= sma) and sent_ok
            if mtf_gate is not None:
                buy_ok = buy_ok and (ms or 0.0) >= mtf_gate
            if buy_ok:
                pos = "LONG"
                entry_px, entry_date = px, d
                equity *= 1 - COST
                action = "BUY"
                trades.append(dict(date=str(d.date()), side="BUY",
                                   px=round(px, 2),
                                   mom6m=round(float(mom6), 4),
                                   thb_mom6m=round(float(thb6), 4)))
        elif px < sma and (mtf_sell_max is None or ms is None
                           or ms <= mtf_sell_max):
            pnl = px / entry_px - 1 - 2 * COST
            equity *= 1 - COST
            trades.append(dict(date=str(d.date()), side="SELL",
                               px=round(px, 2),
                               pnl_pct=round(pnl * 100, 2),
                               days_held=int((d - entry_date).days)))
            pos, entry_px, entry_date = "FLAT", None, None
            action = "SELL"
        mtm = (px / entry_px - 1) * 100 if pos == "LONG" else \
            (trades[-1]["pnl_pct"] if trades and "pnl_pct" in trades[-1]
             else 0.0)
        row = dict(date=str(d.date()), px=round(px, 2),
                   sma200=_f(sma), mom6m=_f(mom6), thb=_f(r["thb"]),
                   thb_mom6m=_f(thb6), pos=pos, action=action,
                   mtm_pct=round(float(mtm), 2),
                   eq=round(equity, 6))
        if sent_gate:
            row["sent"] = _f(r.get("sent"))
        if "mtf_score" in df.columns:
            for c in ("mtf_w", "mtf_m", "mtf_q", "mtf_y", "mtf_score",
                      "mtf_voters"):
                mv = r.get(c)
                row[c] = _f(mv)
        rows.append(row)
        prev_px = px
    return pd.DataFrame(rows), trades, equity


def summarize(led, trades, final_eq, entry_sma_gate=False):
    pnls = [t["pnl_pct"] for t in trades if t["side"] == "SELL"]
    eq = led["eq"].astype(float)
    dr = eq.pct_change().dropna()
    yrs = (pd.Timestamp(led["date"].iloc[-1])
           - pd.Timestamp(led["date"].iloc[0])).days / 365.25
    bh = led["px"].iloc[-1] / led["px"].iloc[0] - 1
    sharpe = float(dr.mean() / dr.std() * np.sqrt(252)) \
        if len(dr) > 2 and dr.std() else None
    maxdd = float((eq / eq.cummax() - 1).min())
    strat = "dual-mom: long if mom6m>0 & thb_mom6m<0; exit if px<sma200; 0.15%/side"
    if entry_sma_gate:
        strat += "; VARIANT entry gate px>=sma200 (mai-dual-momentum-sma200-entry)"
    if "sent" in led.columns and (led["sent"].astype(str)
                                 .str.strip() != "").any():
        strat += "; VARIANT sent-gate entries sent>=0 (OPS-3563 divgate shadow)"
    return {
        "instrument": "MAI index (mai.csv, siamchart EOD)",
        "strategy": strat,
        "window": [led["date"].iloc[0], led["date"].iloc[-1]],
        "n_trades": len([t for t in trades if t["side"] == "BUY"]),
        "n_roundtrips": len(pnls),
        "total_ret_pct": round((final_eq - 1) * 100, 2),
        "mean_pnl_pct": round(float(np.mean(pnls)), 2) if pnls else None,
        "win_rate": round(sum(1 for p in pnls if p > 0) / len(pnls), 3)
        if pnls else None,
        "sharpe": round(sharpe, 2) if sharpe is not None else None,
        "maxdd_pct": round(maxdd * 100, 2),
        "buyhold_ret_pct": round(float(bh * 100), 2),
        "final_pos": led["pos"].iloc[-1],
        "final_mtm_pct": led["mtm_pct"].iloc[-1],
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--from", dest="start", default="2026-12-12")
    ap.add_argument("--to", dest="end", default=None)
    ap.add_argument("--tag", default="oos")
    ap.add_argument("--mtf-log", action="store_true",
                    help="log mtf_* columns to the ledger (no gate)")
    ap.add_argument("--mtf-gate", type=float, default=None,
                    help="FLAT->BUY requires mtf_score >= N (implies --mtf-log)")
    ap.add_argument("--mtf-sell-max", type=float, default=None,
                    help="block px<sma200 exit while mtf_score > N")
    ap.add_argument("--entry-sma-gate", action="store_true",
                    help="variant mai-dual-momentum-sma200-entry: "
                         "FLAT->BUY also requires px >= sma200")
    ap.add_argument("--sent-gate", action="store_true",
                    help="variant OPS-3563 divgate shadow: FLAT->BUY "
                         "additionally requires SET news sentiment >= 0 "
                         "(lagged GDELT series; NaN allowed)")
    a = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    df = load()
    if a.end:
        df = df[df.index <= pd.Timestamp(a.end)]
    if a.mtf_log or a.mtf_gate is not None or a.mtf_sell_max is not None:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import mtf as mtf_mod
        df = df.join(mtf_mod.mtf_features(df, col="px"))
    if a.sent_gate:
        df = df.join(load_sentiment(df.index))
    led, trades, eq = run(df, a.start, a.end, mtf_gate=a.mtf_gate,
                          mtf_sell_max=a.mtf_sell_max,
                          entry_sma_gate=a.entry_sma_gate,
                          sent_gate=a.sent_gate)
    if led.empty:
        print(json.dumps({"tag": a.tag, "start": a.start,
                          "end": a.end or str(df.index[-1].date()),
                          "note": "no rows >= --from yet"}, indent=2))
        return
    led.to_csv(OUT / f"ledger_{a.tag}.csv", index=False)
    with open(OUT / f"trades_{a.tag}.json", "w") as f:
        json.dump(trades, f, indent=2)
    s = summarize(led, trades, eq, entry_sma_gate=a.entry_sma_gate)
    s["tag"] = a.tag
    s["entry_sma_gate"] = bool(a.entry_sma_gate)
    s["start"] = a.start
    s["end"] = a.end or str(df.index[-1].date())
    s["mtf_gate"] = a.mtf_gate
    s["mtf_sell_max"] = a.mtf_sell_max
    with open(OUT / f"summary_{a.tag}.json", "w") as f:
        json.dump(s, f, indent=2)
    print(json.dumps(s, indent=2))


if __name__ == "__main__":
    main()
