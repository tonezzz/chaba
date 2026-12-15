#!/usr/bin/env python3
"""SET50 stock daily screen — OPS-2222 stock-picking path.

Daily job (set-stock-screen.timer, after thai-assets-lab):

1. Downloads the siamchart current-year EOD zip (~8MB, self-healing —
   covers every trading day this year), harvests the SET50 watch
   tickers, and upserts data/set50_stocks/<T>.csv (existing dates
   frozen, new dates appended — fetch_funds.py convention).
2. Computes per-stock trend state vs SMA200 + r5 dip:
     BUY ZONE = close > SMA200 AND r5 <= 0   (gold trend-pullback entry)
     ABOVE    = close > SMA200, r5 > 0       (trend intact, no dip yet)
     BELOW    = close <= SMA200              (trend broken, wait)
3. Posts/edits a card in the DevNestHA 'SET stocks' topic (thread 393)
   via devnest-tg-relay /send on idc03. Signature-gated edit-in-place:
   new card only when buy-zone membership or index regime changes.

State: ~/set-eval/screen_state.json {message_id, signature}
Run:  .venv/bin/python live/set_stock_screen.py [--no-tg] [--dry-run]
"""
import csv
import io
import json
import sys
import urllib.request
import zipfile
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fetch_set50_stocks import (TICKERS, EXTRA, HELD, WATCH,
                                YEAR_URL, YEAR_PATH, UA)
import tg_send

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
STOCKS = DATA / "set50_stocks"
STATE = Path.home() / "set-eval" / "screen_state.json"
SCREEN_JSON = DATA / "set50_stock_screen.json"
RELAY_PORT = 8919
THREAD_ID = 393                  # DevNestHA 'SET stocks' topic
PROJECT_ID = "set-stocks"
SMA_N = 200


def harvest_year():
    """Download year zip (cached per calendar day), yield watch rows."""
    import time
    today = date.today()
    fresh = YEAR_PATH.exists() and \
        time.strftime("%Y-%m-%d", time.localtime(YEAR_PATH.stat().st_mtime)) \
        == today.isoformat()
    if not fresh:
        print("downloading year zip ...")
        req = urllib.request.Request(YEAR_URL, headers=UA)
        with urllib.request.urlopen(req, timeout=300) as r, \
                open(YEAR_PATH, "wb") as f:
            while True:
                chunk = r.read(1 << 20)
                if not chunk:
                    break
                f.write(chunk)
    z = zipfile.ZipFile(YEAR_PATH)
    names = sorted(n for n in z.namelist() if n.endswith(".csv"))
    rows = {t: {} for t in WATCH}
    bad = 0
    for name in names:
        try:
            with z.open(name) as fh:
                text = io.TextIOWrapper(fh, encoding="utf-8",
                                        errors="replace")
                for line in text:
                    p = line.rstrip("\n").split(",")
                    if len(p) < 7 or p[0] not in WATCH:
                        continue
                    dt = p[1]
                    iso = f"{dt[:4]}-{dt[4:6]}-{dt[6:8]}"
                    rows[p[0]][iso] = p[2:7]
        except Exception:
            bad += 1
    print(f"harvested {len(names)} day-files ({bad} bad), "
          f"{sum(len(v) for v in rows.values())} watch rows")
    return rows


def upsert(t, new_rows):
    path = STOCKS / f"{t}.csv"
    merged = {}
    if path.exists():
        with open(path) as f:
            for r in csv.DictReader(f):
                merged[r["date"]] = [r["open"], r["high"], r["low"],
                                     r["close"], r["volume"]]
    n_new = sum(d not in merged for d in new_rows)
    merged.update({d: v for d, v in new_rows.items()})
    if not merged:
        return 0
    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["date", "open", "high", "low", "close", "volume"])
        for d in sorted(merged):
            w.writerow([d] + merged[d])
    return n_new


def stock_state(t):
    df = pd.read_csv(STOCKS / f"{t}.csv", parse_dates=["date"]
                     ).set_index("date")
    c = df["close"].astype(float).sort_index()
    if len(c) < SMA_N + 10:
        return None
    sma = c.rolling(SMA_N).mean()
    r5 = c.pct_change(5)
    r21 = c.pct_change(21)
    r63 = c.pct_change(63)
    mom6 = c.pct_change(126)
    px, s, r5v = c.iloc[-1], sma.iloc[-1], r5.iloc[-1]
    if np.isnan(s) or np.isnan(r5v):
        return None
    zone = ("BUY_ZONE" if px > s and r5v <= 0
            else "ABOVE" if px > s else "BELOW")
    # 52w range position + drawdown from the high — the risk block that
    # says whether a "dip" is a shallow pullback or a blow-off unwind.
    w = c.tail(252)
    hi, lo = float(w.max()), float(w.min())
    pos52 = float((px - lo) / (hi - lo)) if hi > lo else None
    dd_high = float(px / hi - 1) if hi > 0 else None
    return dict(t=t, px=float(px), sma=float(s),
                dist_sma=float(px / s - 1), r5=float(r5v),
                r21=float(r21.iloc[-1]) if not np.isnan(r21.iloc[-1])
                else None,
                r63=float(r63.iloc[-1]) if not np.isnan(r63.iloc[-1])
                else None,
                mom6=float(mom6.iloc[-1]) if len(c) > 126
                and not np.isnan(mom6.iloc[-1]) else None,
                pos52=pos52, dd_high=dd_high,
                zone=zone, date=str(c.index[-1].date()))


def index_ctx():
    df = pd.read_csv(DATA / "set50.csv", parse_dates=["date"]
                     ).set_index("date")
    c = df["close"].astype(float).sort_index()
    sma = c.rolling(SMA_N).mean()
    r5 = c.pct_change(5)
    px, s = c.iloc[-1], sma.iloc[-1]
    return dict(px=float(px), sma=float(s),
                r5=float(r5.iloc[-1]),
                above=bool(px > s),
                date=str(c.index[-1].date()))


def fmt_pct(x, w=6):
    return f"{x*100:+.{1 if abs(x)<0.1 else 0}f}%".rjust(w) \
        if x is not None else " " * w


def card_text(states, idx):
    bz = sorted([s for s in states if s["zone"] == "BUY_ZONE"],
                key=lambda s: -(s["mom6"] or -9))
    ab = [s for s in states if s["zone"] == "ABOVE"]
    be = [s for s in states if s["zone"] == "BELOW"]
    lines = [f"SET50 stock screen — {idx['date']}",
             f"SET50 {idx['px']:,.1f} ({fmt_pct(idx['r5'])} r5) "
             f"{'above' if idx['above'] else 'BELOW'} sma200",
             ""]
    if not idx["above"]:
        lines.append("⚠ INDEX BELOW SMA200 — hostile regime for "
                     "buy-zone entries (set_trail_backtest 2023+: "
                     "-0.9%/trade, 26% win). Size small, prefer "
                     "the -6/-9% rungs, no chase.")
        lines.append("")
    lines.append(f"BUY ZONE ({len(bz)}): above sma200 + r5 dip")
    lines.append("  (rng52 = position in 52w range, ddH = drawdown "
                 "from 52w high, r63 = ~3m momentum)")
    for s in bz:
        m6 = f"6m {s['mom6']*100:+.0f}%" if s["mom6"] is not None else ""
        risk = ""
        if s.get("pos52") is not None:
            risk = (f"rng{s['pos52']*100:.0f}% "
                    f"ddH {s['dd_high']*100:+.0f}%")
        if s.get("r63") is not None:
            risk += f" r63 {s['r63']*100:+.0f}%"
        lines.append(f"• {s['t']:<7} {s['px']:>8.2f} "
                     f"r5 {s['r5']*100:+.1f}% {m6} {risk}")
    lines.append("")
    lines.append(f"ABOVE sma200 no dip ({len(ab)}): "
                 + ", ".join(sorted(s["t"] for s in ab)) or "-")
    below_mom = sorted([s for s in be if s["mom6"] is not None],
                       key=lambda s: -s["mom6"])[:5]
    if below_mom:
        lines.append("BELOW sma200 but top 6m mom (recovery watch): "
                     + ", ".join(f"{s['t']} {s['mom6']*100:+.0f}%"
                                 for s in below_mom))
    lines.append(f"BELOW sma200 total: {len(be)}")
    return "\n".join(lines)[:3500]


def signature(states, idx):
    bz = tuple(sorted(s["t"] for s in states if s["zone"] == "BUY_ZONE"))
    return json.dumps({"idx_above": idx["above"], "buy_zone": bz})


def main():
    no_tg = "--no-tg" in sys.argv
    dry = "--dry-run" in sys.argv
    rows = harvest_year()
    n_new = sum(upsert(t, rows[t]) for t in WATCH)
    print(f"upserted {n_new} new rows across {len(WATCH)} tickers")

    # TICKERS = SET50 screen universe; +HELD so portfolio-held names get
    # px/zone in screen JSON for pulse ladders + sync marks (OPS-2547)
    states = [s for t in TICKERS + HELD if (s := stock_state(t))]
    idx = index_ctx()
    text = card_text(states, idx)
    print("\n" + text + "\n")
    SCREEN_JSON.write_text(json.dumps(
        {"date": idx["date"], "index": idx, "stocks": states},
        indent=2))
    if dry or no_tg:
        return

    sig = signature(states, idx)
    st = json.loads(STATE.read_text()) if STATE.exists() else {}
    mid = st.get("message_id")
    resp = tg_send.send_relay(
        RELAY_PORT, text, thread_id=THREAD_ID, project_id=PROJECT_ID,
        edit_message_id=mid if st.get("signature") == sig else None)
    ok = bool(resp and resp.get("ok"))
    if not ok and resp and "not modified" in str(resp.get("error", "")):
        ok = True   # Telegram 400 when edited text == current text
    new_mid = (resp or {}).get("message_id") or mid
    if ok and new_mid:
        STATE.write_text(json.dumps(
            {"message_id": int(new_mid), "signature": sig,
             "updated": date.today().isoformat()}))
        print(f"TG {'edit' if mid else 'post'} ok mid={new_mid}")
    else:
        print(f"TG send failed: {resp}")


if __name__ == "__main__":
    main()
