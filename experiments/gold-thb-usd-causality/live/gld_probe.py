#!/usr/bin/env python3
"""GLD probe ledger — OPS-0140 first-probe plumbing (Tony-approved
2026-12-18: both-tiny probe, ~15-50k THB per lane).

Signal: extgate-gdxgate advisor actions on the GOLD legs, read back
from the forecast ledger (predictions.jsonl) — the same canonical
record the benchmark scores. USD leg drives the position (GLD tracks
LBMA AM fix in THB ≈ XAU/USD x FX, not dealer baht-gold premium);
THB-leg action is recorded as context only.

Mapping: ACCUMULATE -> target LONG GLD; DISTRIBUTE -> flat;
HOLD/gated -> keep current position. Fills proxy at latest GLD close
(decision lands pre-open; overnight gap risk noted, not modeled).

Costs: 0.25% roundtrip (SET commission ~0.15% + sell tax ~0.1%,
conservative vs the 0.15%/side paper convention).

State: ~/gold-eval/probe/gld_probe_state.json
Ledger: ~/gold-eval/probe/gld_probe_ledger.csv (append-only)
Data:   data/gld.csv — GLD.BK (KTAM Gold Tracker ETF) daily bars via
        Yahoo, appended once per run.

Run: .venv/bin/python live/gld_probe.py
"""
from __future__ import annotations

import json
import sys
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd

LAB = Path(__file__).resolve().parent.parent / "data"
LEDGER_DIR = Path.home() / "gold-eval" / "forecast"
PROBE_DIR = Path.home() / "gold-eval" / "probe"
STATE = PROBE_DIR / "gld_probe_state.json"
LEDGER = PROBE_DIR / "gld_probe_ledger.csv"
GLD_CSV = LAB / "gld.csv"

THEORY = "gold-jump-hazard-regime-extgate-gdxgate"
COST_RT = 0.0025           # 0.25% roundtrip, SET equity costs
ICT = timezone(timedelta(hours=7))
YF = ("https://query1.finance.yahoo.com/v8/finance/chart/GLD.BK"
      "?interval=1d&range={rng}")
HDRS = {"User-Agent": "Mozilla/5.0"}


def fetch_gld() -> pd.DataFrame:
    """Latest GLD.BK daily bars; merge-append to data/gld.csv."""
    rng = "6mo" if GLD_CSV.exists() else "2y"
    req = urllib.request.Request(YF.format(rng=rng), headers=HDRS)
    d = json.load(urllib.request.urlopen(req, timeout=30))
    r = d["chart"]["result"][0]
    q = r["indicators"]["quote"][0]
    df = pd.DataFrame({
        "date": pd.to_datetime(r["timestamp"], unit="s").strftime("%Y-%m-%d"),
        "open": q["open"], "high": q["high"], "low": q["low"],
        "close": q["close"], "volume": q["volume"],
    }).dropna(subset=["close"])
    if GLD_CSV.exists():
        old = pd.read_csv(GLD_CSV)
        df = (pd.concat([old, df]).drop_duplicates("date")
                .sort_values("date").tail(1500))
    df.to_csv(GLD_CSV, index=False)
    return df


def latest_actions() -> dict[str, dict]:
    """Latest emitted action per leg for THEORY from predictions.jsonl."""
    out = {}
    p = LEDGER_DIR / "predictions.jsonl"
    if not p.exists():
        return out
    for line in p.read_text().splitlines():
        try:
            rec = json.loads(line)
        except Exception:
            continue
        if rec.get("theory_id") != THEORY:
            continue
        fc = rec.get("forecast") or {}
        asset = (rec.get("asset") or "").upper()
        leg = fc.get("leg") or \
            ("usd" if "USD" in asset else
             "thb" if "THB" in asset else None)
        if not leg:
            continue
        out[leg] = {
            "action": fc.get("action"),
            "regime": fc.get("regime"),
            "date": (rec.get("created_ts") or "")[:10],
        }
    return out


def main() -> int:
    today = datetime.now(ICT).date()
    try:
        gld = fetch_gld()
    except Exception as e:
        print(f"gld_probe: GLD fetch failed ({e}) — ledger unchanged")
        return 0

    last = gld.iloc[-1]
    px, gdate = float(last["close"]), str(last["date"])[:10]

    PROBE_DIR.mkdir(parents=True, exist_ok=True)
    fresh = not STATE.exists()
    try:
        st = json.loads(STATE.read_text())
    except Exception:
        st = {}
    st.setdefault("pos", 0)
    st.setdefault("eq", 1.0)
    st.setdefault("bh_eq", 1.0)
    st.setdefault("n_trades", 0)

    if fresh:
        # probe baseline = latest close; bh tracks from probe start,
        # not from the 2y fetch window
        st.update({"bh_px0": px, "prev_close": px,
                   "last_gld_date": gdate})

    # --- mark equity forward over new GLD closes since last run ---
    seg = gld[gld["date"] > st["last_gld_date"]]
    prev_close = st["prev_close"]
    for _, r in seg.iterrows():
        c = float(r["close"])
        if st["pos"] and prev_close:
            st["eq"] *= c / prev_close
        st["bh_eq"] = c / st["bh_px0"]
        prev_close = c
        st["last_gld_date"] = str(r["date"])[:10]
    st["prev_close"] = prev_close

    acts = latest_actions()
    usd, thb = acts.get("usd") or {}, acts.get("thb") or {}
    action, regime = usd.get("action") or "NO_SIGNAL", usd.get("regime") or ""

    signal = ""
    if action == "ACCUMULATE" and st["pos"] == 0:
        st["pos"] = 1
        st["entry_px"], st["entry_date"] = px, today.isoformat()
        st["eq"] *= 1 - COST_RT / 2
        st["n_trades"] += 1
        signal = f"SIGNAL BUY GLD ~{px:.2f} ({regime})"
    elif action == "DISTRIBUTE" and st["pos"] == 1:
        pnl = px / st["entry_px"] - 1 - COST_RT
        st["pos"] = 0
        st["eq"] *= 1 - COST_RT / 2
        st["n_trades"] += 1
        st["last_trade_pnl"] = round(pnl * 100, 2)
        signal = (f"SIGNAL SELL GLD ~{px:.2f} "
                  f"(pnl {pnl*100:+.2f}%, {regime})")

    st["eq"] = round(st["eq"], 6)
    st["bh_eq"] = round(st["bh_eq"], 6)
    STATE.write_text(json.dumps(st, indent=1))

    row = {"date": today.isoformat(), "gld_date": gdate, "gld_px": px,
           "usd_action": action, "usd_regime": regime,
           "thb_action": thb.get("action"), "thb_regime": thb.get("regime"),
           "pos": st["pos"], "eq": st["eq"], "bh_eq": st["bh_eq"],
           "n_trades": st["n_trades"], "signal": signal}
    hdr = not LEDGER.exists()
    with LEDGER.open("a") as f:
        if hdr:
            f.write(",".join(row) + "\n")
        f.write(",".join(str(row[k]) for k in row) + "\n")

    print(f"gld_probe {today}: GLD {px} ({gdate}) | "
          f"usd={action}({regime}) thb={thb.get('action')} | "
          f"pos={st['pos']} eq={st['eq']:.4f} bh={st['bh_eq']:.4f} "
          f"trades={st['n_trades']}" + (f" | {signal}" if signal else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
