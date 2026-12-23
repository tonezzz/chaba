#!/usr/bin/env python3
"""fetch_crypto_bars.py — daily crypto bars into the lab data dir.

Card etoro-universe-instrument-catalog-evalua-7b8e56. Free public source:
Binance spot klines (no auth, no key). Fallback: stooq (BTCUSD etc.)
for majors Binance doesn't carry.

Output: data/<base>_usdt.csv  (date,open,high,low,close,volume)
Append-only dedupe on date — same contract as fetch_global_indexes.py.
Advisory data only; nothing consumes these for trading.

Usage:
    fetch_crypto_bars.py                 # refresh the default set
    fetch_crypto_bars.py --symbols BTC ETH SOL --years 5
"""
from __future__ import annotations

import argparse
import csv
import json
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "data"
BINANCE = ("https://api.binance.com/api/v3/klines?symbol={sym}"
           "&interval=1d&startTime={ms}&limit=1000")
STOOQ = ("https://stooq.com/q/d/l/?s={sym}&i=d")
UA = {"User-Agent": "Mozilla/5.0 (chaba lab research)"}

# eToro crypto majors -> Binance USDT pair (None = try {base}USDT anyway)
DEFAULT_SYMBOLS = [
    "BTC", "ETH", "XRP", "SOL", "DOGE", "ADA", "LINK", "AVAX", "DOT",
    "LTC", "BCH", "ETC", "XLM", "ALGO", "ATOM", "NEAR", "APT", "ARB",
    "OP", "INJ", "SUI", "SEI", "TIA", "FIL", "RENDER", "FET", "IMX",
    "THETA", "WAVES", "EGLD", "KCS", "AAVE", "MKR", "COMP", "SNX",
    "YFI", "EOS", "XTZ", "VET", "ICP", "HBAR", "FLOW", "ZEC", "DASH",
    "QNT", "ONE", "PENGU", "BONK", "WIF", "FLOKI", "SHIB", "PEPE",
    "ENA", "TAO", "TON", "TRUMP", "JUP", "PYTH", "STRK", "POL",
    "GALA", "CHZ", "BAT", "ZRX", "LRC", "STORJ", "NEO", "DGB",
    "BTG", "ZEN", "XMR", "MANA", "SAND", "AXS", "GRT", "MKR",
    "CRV", "BAL", "LDO", "ENS", "GNO", "KSM", "ROSE", "OCEAN",
    "UNI", "CAKE", "FLR", "AMP", "BAND", "ONT", "STX", "HYPE",
    "W", "WLFI", "TRB", "MORPHO", "SKY", "ORDI", "B", "I",
]


def _get(url: str, timeout: int = 30) -> bytes:
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def fetch_binance(base: str, years: int) -> list[list]:
    """-> rows [date, o, h, l, c, v] ascending, or [] if pair missing."""
    sym = base.upper() + "USDT"
    start_ms = int((datetime.now(timezone.utc).timestamp()
                    - years * 365.25 * 86400) * 1000)
    out = []
    cur = start_ms
    end_ms = int(datetime.now(timezone.utc).timestamp() * 1000)
    while cur < end_ms:
        url = BINANCE.format(sym=sym, ms=cur)
        try:
            raw = json.loads(_get(url))
        except Exception:
            return []
        if not isinstance(raw, list) or not raw:
            break
        for k in raw:
            d = datetime.fromtimestamp(k[0] / 1000, timezone.utc)
            out.append([d.strftime("%Y-%m-%d"),
                        float(k[1]), float(k[2]), float(k[3]),
                        float(k[4]), float(k[5])])
        cur = raw[-1][0] + 1
        if len(raw) < 1000:
            break
        time.sleep(0.15)
    # dedupe ascending
    seen, rows = set(), []
    for r in sorted(out):
        if r[0] not in seen:
            seen.add(r[0])
            rows.append(r)
    return rows


def fetch_stooq(base: str, years: int) -> list[list]:
    """stooq fallback for majors: btc -> btcusd."""
    sym = {"BTC": "btcusd", "ETH": "ethusd"}.get(
        base.upper(), base.lower() + "usd")
    try:
        txt = _get(STOOQ.format(sym=urllib.parse.quote(sym))).decode()
    except Exception:
        return []
    rows = []
    for ln in txt.splitlines():
        p = ln.split(",")
        if len(p) >= 5 and p[0] != "Date":
            try:
                rows.append([p[0], float(p[1]), float(p[2]),
                             float(p[3]), float(p[4]),
                             float(p[5]) if len(p) > 5 else 0])
            except ValueError:
                continue
    cutoff = (datetime.now(timezone.utc).timestamp()
              - years * 365.25 * 86400)
    rows = [r for r in rows
            if datetime.fromisoformat(r[0]).replace(
                tzinfo=timezone.utc).timestamp() >= cutoff]
    return rows


def merge_write(path: Path, rows: list[list]) -> int:
    """Append-only dedupe on date; returns total rows on disk."""
    existing = {}
    if path.exists():
        with path.open() as f:
            for r in csv.reader(f):
                if r and r[0] != "date":
                    existing[r[0]] = r
    for r in rows:
        existing[r[0]] = [str(x) for x in r]
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["date", "open", "high", "low", "close", "volume"])
        for d in sorted(existing):
            w.writerow(existing[d])
    return len(existing)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--symbols", nargs="*", default=None)
    ap.add_argument("--years", type=float, default=5)
    ap.add_argument("--out-dir", type=Path, default=DATA)
    args = ap.parse_args()
    symbols = args.symbols or DEFAULT_SYMBOLS
    DATA.mkdir(exist_ok=True)
    ok, fail = [], []
    for i, base in enumerate(symbols):
        base = base.upper()
        rows = fetch_binance(base, args.years)
        src = "binance"
        if not rows:
            rows = fetch_stooq(base, args.years)
            src = "stooq"
        if rows:
            n = merge_write(args.out_dir / f"{base.lower()}_usdt.csv",
                            rows)
            ok.append(base)
            print(f"[{i+1}/{len(symbols)}] {base:8s} {src:7s} "
                  f"{len(rows)} new, {n} total", flush=True)
        else:
            fail.append(base)
            print(f"[{i+1}/{len(symbols)}] {base:8s} NO DATA",
                  flush=True)
        time.sleep(0.2)
    print(f"\nok={len(ok)} fail={len(fail)}")
    if fail:
        print("no-data:", " ".join(fail))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
