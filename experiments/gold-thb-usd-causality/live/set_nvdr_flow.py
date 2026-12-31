#!/usr/bin/env python3
"""SET NVDR flow signals — per-stock foreign-demand pressure.

NVDRs are non-voting depository receipts: foreign investors buy them when a
stock's foreign-room (FOL) quota is exhausted, so net NVDR buying measures
unmet foreign demand leaking through the capped channel. ``percent_volume``
= NVDR volume as % of the underlying stock's volume — room-pressure
intensity. ``percent_of_paid_up_capital`` (outstanding file) = how large the
NVDR overhang already is relative to the share base.

Sources (forward-accrual via fetch_set_market_live.py; NVDR stock history
only reaches ~1 month via --backfill-nvdr — treat early reads as accruing
evidence, not backtest):
  data/set_nvdr_stock_daily.csv       per-stock daily NVDR buy/sell/net
  data/set_nvdr_outstanding.csv       NVDR outstanding / paid-up capital %
  data/set_nvdr_comparative_daily.csv NVDR share of market volume/value

DESCRIPTIVE ONLY — same contract as set_positions_risk.py: facts a human
reads; no orders, no sizing, no trade rules.

Usage:
  set_nvdr_flow.py                 # market line + top accum/distrib table
  set_nvdr_flow.py --top 20        # wider table
  set_nvdr_flow.py --json          # machine-readable dump
  set_nvdr_flow.py TICKER [TICKER] # per-name cells for the brief
"""
import argparse
import json
from pathlib import Path

import pandas as pd

DATA = Path(__file__).resolve().parents[1] / "data"
STOCK_CSV = DATA / "set_nvdr_stock_daily.csv"
OUT_CSV = DATA / "set_nvdr_outstanding.csv"
COMP_CSV = DATA / "set_nvdr_comparative_daily.csv"

W20 = 20      # signal window (trading days; file only holds ~22 so far)
W5 = 5
HOT_PCTVOL = 10.0   # NVDR >=10% of underlying volume = room-pressure name


def _f(v, default=0.0):
    try:
        if v != v:  # nan
            return default
        return float(v)
    except (TypeError, ValueError):
        return default


def stock_signals():
    """symbol -> {net5d, net20d, pctvol20, out_pct, state, last}.

    net5d/net20d: summed net NVDR value (THB) over trailing windows.
    pctvol20: mean NVDR volume as % of underlying volume.
    out_pct: latest NVDR outstanding / paid-up capital % (may be absent).
    state: ACCU / DIST / FLAT — direction of net20d; intensity lives in
    pctvol20, not the state word.
    """
    out = {}
    if STOCK_CSV.exists():
        df = pd.read_csv(STOCK_CSV)
        df["date"] = pd.to_datetime(df["date"], errors="coerce")
        df["net_value"] = pd.to_numeric(df["net_value"],
                                        errors="coerce").fillna(0.0)
        df["pct"] = pd.to_numeric(df["percent_volume"],
                                  errors="coerce")
        for sym, g in df.groupby("symbol"):
            g = g.sort_values("date")
            out[str(sym)] = {
                "net5d": float(g["net_value"].tail(W5).sum()),
                "net20d": float(g["net_value"].tail(W20).sum()),
                "pctvol20": _f(g["pct"].tail(W20).mean()),
                "last": str(g["date"].iloc[-1].date()),
            }
    if OUT_CSV.exists():
        od = pd.read_csv(OUT_CSV)
        od["date"] = pd.to_datetime(od["date"], errors="coerce")
        od["pct_cap"] = pd.to_numeric(od["percent_of_paid_up_capital"],
                                      errors="coerce")
        for _, r in od.sort_values("date").groupby("symbol").tail(1).iterrows():
            sym = str(r["symbol"])
            if sym in out:
                out[sym]["out_pct"] = _f(r["pct_cap"])
    for s in out.values():
        n = s["net20d"]
        s["state"] = "ACCU" if n > 0 else "DIST" if n < 0 else "FLAT"
        s["hot"] = s["pctvol20"] >= HOT_PCTVOL
    return out


def market_context():
    """Market-level NVDR context: comparative shares + flow breadth."""
    ctx = {"date": None, "pct_mkt_vol": None, "pct_foreign_vol": None,
           "net_value": None, "n_accum": None, "n_names": None}
    if COMP_CSV.exists():
        try:
            c = pd.read_csv(COMP_CSV)
            c["date"] = pd.to_datetime(c["date"], errors="coerce")
            r = c.sort_values("date").iloc[-1]
            ctx.update(date=str(r["date"].date()),
                       pct_mkt_vol=_f(r.get("percent_market_volume")),
                       pct_foreign_vol=_f(r.get("percent_foreign_volume")))
        except (OSError, ValueError, IndexError):
            pass
    sigs = stock_signals()
    if sigs:
        last = max(s["last"] for s in sigs.values())
        ctx["date"] = ctx["date"] or last
        # breadth over names with meaningful 5d NVDR volume
        active = [s for s in sigs.values()
                  if abs(s["net5d"]) > 0 or s["pctvol20"] > 0]
        ctx["n_names"] = len(sigs)
        ctx["n_accum"] = sum(1 for s in active if s["net5d"] > 0)
        ctx["n_active"] = len(active)
    if STOCK_CSV.exists():
        try:
            df = pd.read_csv(STOCK_CSV, usecols=["date", "net_value"])
            df["date"] = pd.to_datetime(df["date"], errors="coerce")
            df["net_value"] = pd.to_numeric(df["net_value"],
                                            errors="coerce").fillna(0.0)
            latest = df["date"].max()
            ctx["net_value"] = float(
                df.loc[df["date"] == latest, "net_value"].sum())
        except (OSError, ValueError):
            pass
    return ctx


def cell(t, sig):
    """Compact wikitext cell for one ticker, e.g. '+117M·28%' or '—'."""
    if not sig:
        return "—"
    n20 = sig["net20d"] / 1e6
    pv = sig["pctvol20"]
    if abs(n20) < 5 and (not pv or pv != pv or pv < 2):
        return "—"          # immaterial NVDR activity
    txt = f"{n20:+.0f}M"
    if pv and pv == pv:
        txt += f"·{pv:.0f}%"
    if sig.get("hot"):
        txt += "🔥"
    return txt


def market_line():
    """One-line market context for the brief header."""
    c = market_context()
    if not c.get("date"):
        return ""
    parts = [f"NVDR mkt {c['date']}"]
    if c.get("net_value") is not None:
        parts.append(f"net {c['net_value'] / 1e9:+.1f}B")
    if c.get("n_active"):
        parts.append(f"{c['n_accum']}/{c['n_active']} names buying")
    if c.get("pct_mkt_vol") is not None:
        parts.append(f"{c['pct_mkt_vol']:.1f}% of mkt vol")
    if c.get("pct_foreign_vol") is not None:
        parts.append(f"{c['pct_foreign_vol']:.0f}% of foreign vol")
    return " · ".join(parts)


def _main():
    ap = argparse.ArgumentParser()
    ap.add_argument("tickers", nargs="*", help="per-name cells")
    ap.add_argument("--top", type=int, default=10)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    if args.json:
        print(json.dumps({"signals": stock_signals(),
                          "market": market_context()},
                         ensure_ascii=False))
        return

    if args.tickers:
        sigs = stock_signals()
        for t in args.tickers:
            print(f"{t}: {cell(t, sigs.get(t))}")
        return

    print(market_line())
    sigs = stock_signals()
    if not sigs:
        print("_no NVDR data (set_nvdr_stock_daily.csv missing)_")
        return
    rows = sorted(sigs.items(), key=lambda kv: -kv[1]["net20d"])
    print(f"\n{'sym':6} {'state':5} {'net20d_M':>10} {'net5d_M':>9} "
          f"{'pctvol':>7} {'out%cap':>7}")
    for sym, s in rows[:args.top]:
        print(f"{sym:6} {s['state']:5} {s['net20d']/1e6:>10.0f} "
              f"{s['net5d']/1e6:>9.0f} {s['pctvol20']:>6.1f}% "
              f"{s.get('out_pct', float('nan')):>6.2f}%")
    print("\n— top distributors —")
    for sym, s in rows[-args.top:][::-1]:
        if s["net20d"] >= 0:
            break
        print(f"{sym:6} {s['state']:5} {s['net20d']/1e6:>10.0f} "
              f"{s['net5d']/1e6:>9.0f} {s['pctvol20']:>6.1f}% "
              f"{s.get('out_pct', float('nan')):>6.2f}%")


if __name__ == "__main__":
    _main()
