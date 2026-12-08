#!/usr/bin/env python3
"""Load gold-lab CSVs into postgres market_bars (chaba DB, tony-dell).

Reads data/*.csv produced by collect.py / collect_intraday.py and upserts
into market_bars (symbol, interval, ts, o/h/l/c/v) via `docker exec
chaba-postgres-16 psql` COPY — no python postgres driver needed.

Idempotent: safe to run daily; ON CONFLICT refreshes values.
Non-fatal by design — the caller wraps with `|| true` so a DB outage
never blocks the lesson upsert.

Env: PSQL_DOCKER_CONTAINER (default chaba-postgres-16),
     DATABASE_URL ignored — container-local socket auth via -U chaba.
"""
import csv
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).parent
DATA = ROOT / "data"
CONTAINER = "chaba-postgres-16"
PGUSER = "chaba"
PGDB = "chaba"

# file -> (symbol, interval, has_ohlc)
DAILY = {
    "xau_usd.csv": ("GC=F", "1d", False),
    "usd_thb.csv": ("THB=X", "1d", True),
    "usd_eur.csv": ("EURUSD=X", "1d", False),
    "xag_usd.csv": ("SI=F", "1d", False),
    "wti.csv": ("CL=F", "1d", False),
    "brent.csv": ("BZ=F", "1d", False),
    "real10y.csv": ("DFII10", "1d", False),
    "nominal10y.csv": ("DGS10", "1d", False),
    "fedfunds.csv": ("DFF", "1d", False),
    "breakeven10y.csv": ("T10YIE", "1d", False),
    "gld.csv": ("GLD", "1d", False),
    "dxy.csv": ("DX-Y.NYB", "1d", False),
    "vix.csv": ("VIX", "1d", False),
    "fed_balance.csv": ("WALCL", "1d", False),
    "zq.csv": ("ZQ=F", "1d", False),
    "gdx.csv": ("GDX", "1d", False),
    "spx.csv": ("GSPC", "1d", False),
    "hg.csv": ("HG=F", "1d", False),
    "dgs2.csv": ("DGS2", "1d", False),
    "dfii5.csv": ("DFII5", "1d", False),
    "t5yie.csv": ("T5YIE", "1d", False),
}
INTRADAY = {
    "gc_f_5m.csv": ("GC=F", "5m"),
    "gc_f_1h.csv": ("GC=F", "1h"),
    "thb_x_1h.csv": ("THB=X", "1h"),
    "thb_x_15m.csv": ("THB=X", "15m"),
    "dxy_1h.csv": ("DX-Y.NYB", "1h"),
}

HEADER = ["symbol", "interval", "ts", "open", "high", "low", "close",
          "volume"]


def rows_daily(fname, symbol, interval, has_ohlc):
    p = DATA / fname
    if not p.exists():
        return
    with p.open() as f:
        for r in csv.DictReader(f):
            d = (r.get("date") or "").strip()
            if not d:
                continue
            try:
                ts = f"{d} 00:00:00+00"
                if has_ohlc:
                    o, h, l = (r.get(k) or "" for k in
                               ("open", "high", "low"))
                    c = r.get("close") or ""
                    yield [symbol, interval, ts, o, h, l, c, ""]
                else:
                    c = r.get("close") or next(
                        (v for k, v in r.items() if k != "date"), "")
                    yield [symbol, interval, ts, "", "", "", c, ""]
            except Exception:
                continue


def rows_intraday(fname, symbol, interval):
    p = DATA / fname
    if not p.exists():
        return
    with p.open() as f:
        for r in csv.DictReader(f):
            try:
                t = int(r["ts"])
                ts = datetime.fromtimestamp(t, timezone.utc).strftime(
                    "%Y-%m-%d %H:%M:%S+00")
                yield [symbol, interval, ts, r.get("open") or "",
                       r.get("high") or "", r.get("low") or "",
                       r.get("close") or "", r.get("volume") or ""]
            except Exception:
                continue


def main() -> int:
    out = []
    for fname, (sym, iv, ohlc) in DAILY.items():
        out.extend(rows_daily(fname, sym, iv, ohlc) or [])
    for fname, (sym, iv) in INTRADAY.items():
        out.extend(rows_intraday(fname, sym, iv) or [])
    if not out:
        print("load_bars: no rows", file=sys.stderr)
        return 1

    lines = [
        "CREATE UNLOGGED TABLE IF NOT EXISTS market_bars_stage "
        "(LIKE market_bars INCLUDING DEFAULTS);",
        "TRUNCATE market_bars_stage;",
        "\\copy market_bars_stage FROM STDIN WITH CSV HEADER",
    ]
    import io
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(HEADER)
    for r in out:
        w.writerow(r)
    lines.append(buf.getvalue().rstrip("\n"))
    lines += [
        "\\.",
        "INSERT INTO market_bars SELECT * FROM market_bars_stage "
        "ON CONFLICT (symbol, interval, ts) DO UPDATE SET "
        "open=EXCLUDED.open, high=EXCLUDED.high, low=EXCLUDED.low, "
        "close=EXCLUDED.close, volume=EXCLUDED.volume;",
        "TRUNCATE market_bars_stage;",
    ]
    script = "\n".join(lines) + "\n"
    proc = subprocess.run(
        ["docker", "exec", "-i", CONTAINER, "psql", "-U", PGUSER,
         "-d", PGDB, "-v", "ON_ERROR_STOP=1", "-q"],
        input=script, capture_output=True, text=True, timeout=300)
    if proc.returncode != 0:
        print(f"load_bars: psql failed: {proc.stderr[-500:]}",
              file=sys.stderr)
        return 1
    print(f"load_bars: upserted {len(out)} bars "
          f"({len(DAILY)} daily + {len(INTRADAY)} intraday files)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
