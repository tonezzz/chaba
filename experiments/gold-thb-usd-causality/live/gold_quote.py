#!/usr/bin/env python3
"""Realtime gold quote for order placement (DEV-3556).

Fetches GC=F (gold futures) + THB=X (USDTHB) live from Yahoo via
watch.yahoo_last, converts to THB/BG and USD/BG, applies the YLG spot
basis correction, and prints an estimated YLG bid/ask plus a tranche
ladder. Advisory only — no orders are placed.

Basis: GC=F trades ~0.4-0.7% above YLG spot. Calibrated 2026-12-28:
GC=F 3613.6 -> est mid $1701.2 vs actual YLG $1701/$1703 (factor 0.9955).

Usage:
  python3 live/gold_quote.py            # quote + ladder
  python3 live/gold_quote.py --ladder   # ladder only
  python3 live/gold_quote.py --basis 0.994 --json
"""
import argparse
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import watch as w

ICT = timezone(timedelta(hours=7))
BG_OZ = 0.4729          # troy oz of pure gold per 1 baht-weight (96.5%)
YLG_BASIS = 0.9955      # GC=F futures -> YLG spot mid factor
YLG_HALF_SPREAD = 0.0012  # ~12bp round-trip -> ~6bp each side of mid
LADDER_OFFSETS = (-0.005, -0.01, -0.015, -0.02)


def quote(basis=YLG_BASIS):
    xau, xau_ts = w.yahoo_last("GC=F")
    thb, thb_ts = w.yahoo_last("THB=X", "1h", "5d")
    if xau is None or thb is None:
        return None
    fut_usd_bg = xau * BG_OZ
    mid_usd = fut_usd_bg * basis
    return {
        "at": datetime.now(ICT).isoformat(timespec="seconds"),
        "gc_f": xau, "gc_f_ts": xau_ts.astimezone(ICT).isoformat(timespec="minutes") if xau_ts else None,
        "usdthb": thb, "usdthb_ts": thb_ts.astimezone(ICT).isoformat(timespec="minutes") if thb_ts else None,
        "futures_usd_bg": round(fut_usd_bg, 1),
        "ylg_mid_usd_bg": round(mid_usd, 1),
        "ylg_bid_usd_bg": round(mid_usd * (1 - YLG_HALF_SPREAD), 1),
        "ylg_ask_usd_bg": round(mid_usd * (1 + YLG_HALF_SPREAD), 1),
        "thb_bg_at_usdthb": round(mid_usd * thb),
        "ladder_usd_bg": {f"{o*100:+.1f}%": round(mid_usd * (1 + o))
                          for o in (0.0,) + LADDER_OFFSETS},
    }


def fmt(q):
    out = [
        f"gold-quote {q['at']}",
        f"  GC=F {q['gc_f']:.1f} ({q['gc_f_ts']})   USDTHB {q['usdthb']:.2f} ({q['usdthb_ts']})",
        f"  futures-implied: ${q['futures_usd_bg']}/BG",
        f"  YLG est: bid ${q['ylg_bid_usd_bg']} / ask ${q['ylg_ask_usd_bg']} / mid ${q['ylg_mid_usd_bg']} per BG",
        f"  THB/BG ~{q['thb_bg_at_usdthb']:,}",
        "  ladder (USD bid per BG, vs mid):",
    ]
    for k, v in q["ladder_usd_bg"].items():
        out.append(f"    {k:>6} -> ${v}")
    return "\n".join(out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--basis", type=float, default=YLG_BASIS)
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--ladder", action="store_true", help="ladder section only")
    args = ap.parse_args()
    q = quote(args.basis)
    if q is None:
        print("quote fetch failed", file=sys.stderr)
        sys.exit(1)
    if args.json:
        print(json.dumps(q, indent=1))
    elif args.ladder:
        for k, v in q["ladder_usd_bg"].items():
            print(f"{k:>6} -> ${v}")
    else:
        print(fmt(q))


if __name__ == "__main__":
    main()
