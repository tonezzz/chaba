#!/usr/bin/env python3
"""SET intraday forward collector — Yahoo chart API, stdlib only.

Collects 5m/15m/1h bars for the SET100 constituent universe, broad SET/MAI
index references, and TDEX. Yahoo only exposes a trailing intraday window,
so the value of this script is forward accumulation: append/dedupe every day
and history survives after Yahoo forgets it.

The chart response also carries useful market metadata (official previous
close, day high/low/volume, 52-week bounds, instrument names). Those fields
are now retained in quote snapshots and a small market summary instead of
being discarded. Existing per-series bar CSVs keep their original schema.

Default output:
  experiments/gold-thb-usd-causality/data/set_intraday/<symbol>_<interval>.csv

Bar schema: ts,open,high,low,close,volume — ts is epoch seconds UTC.
"""
import argparse
import csv
import json
import statistics
import sys
import time
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
REPO = ROOT.parent.parent
DEFAULT_OUT = REPO / "experiments" / "gold-thb-usd-causality" / "data" / "set_intraday"
PIT_FILE = REPO / "experiments" / "gold-thb-usd-causality" / "data" / "set_constituents_pit.csv"
STOCK_PANEL_DIR = REPO / "experiments" / "gold-thb-usd-causality" / "data" / "set100_stocks"
WATCHLIST_FILE = Path(__file__).resolve().parent / "set_intraday_watchlist.txt"
PANEL_INDEX_TICKERS = {"SET", "SET50", "SET100", "SETHD", "MAI"}
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) chaba-set-intraday-collector"}

REFERENCE_SYMBOLS = ["^SET.BK", "^SET50.BK", "^SET100.BK", "^MAI.BK", "TDEX.BK"]
LEGACY_SET50 = """ADVANC AOT AWC BANPU BBL BCP BDMS BEM BH BJC BTS CBG CCET COM7
CPALL CPF CPN CRC DELTA EGCO GPSC GULF HMPRO IVL KBANK KCE KKP KTB KTC
LH MINT MTC OR OSP PTT PTTEP PTTGC RATCH SCB SCC SCGP TCAP TIDLOR TISCO
TLI TOP TRUE TTB TU VGI WHA""".split()
INTERVAL_DAYS = {"5m": 29, "15m": 59, "1h": 730}
INTERVAL_PRIORITY = {"5m": 0, "15m": 1, "1h": 2}

QUOTE_FIELDS = [
    "collected_at", "symbol", "source_interval", "currency", "exchange_name",
    "full_exchange_name", "instrument_type", "long_name", "short_name",
    "first_trade_date", "regular_market_time", "regular_market_price",
    "regular_market_change_percent", "fullday_price", "fullday_change",
    "fullday_change_percent", "previous_close", "chart_previous_close",
    "day_open", "regular_market_day_high", "regular_market_day_low",
    "regular_market_volume", "fifty_two_week_high", "fifty_two_week_low",
    "first_bar_open", "last_bar_close", "rows_fetched", "rows_added",
    "rows_total", "first_ts", "last_ts",
]
MARKET_SUMMARY_FIELDS = [
    "collected_at", "universe", "universe_asof", "symbols_attempted",
    "series_attempted", "series_ok", "errors", "expected_symbols",
    "partial_universe", "equity_quotes", "up", "down", "flat",
    "mean_change_pct", "median_change_pct", "total_volume",
]
META_MAP = {
    "currency": "currency",
    "exchangeName": "exchange_name",
    "fullExchangeName": "full_exchange_name",
    "instrumentType": "instrument_type",
    "longName": "long_name",
    "shortName": "short_name",
    "firstTradeDate": "first_trade_date",
    "regularMarketTime": "regular_market_time",
    "regularMarketPrice": "regular_market_price",
    "regularMarketChangePercent": "regular_market_change_percent",
    "fulldayPrice": "fullday_price",
    "fulldayChange": "fullday_change",
    "fulldayChangePercent": "fullday_change_percent",
    "previousClose": "previous_close",
    "chartPreviousClose": "chart_previous_close",
    "regularMarketDayHigh": "regular_market_day_high",
    "regularMarketDayLow": "regular_market_day_low",
    "regularMarketVolume": "regular_market_volume",
    "fiftyTwoWeekHigh": "fifty_two_week_high",
    "fiftyTwoWeekLow": "fifty_two_week_low",
}


def safe_symbol(symbol):
    return symbol.replace("^", "").replace(".", "_").replace("-", "_").lower()


def _iso_date(value):
    try:
        return date.fromisoformat(str(value))
    except (TypeError, ValueError):
        return None


def load_current_set100(path=PIT_FILE, asof=None):
    """Return latest known current SET100 constituents from the tracked PIT file.

    If the file's latest validity horizon is in the past, use that horizon as
    the as-of date rather than silently dropping all coverage when the PIT file
    becomes stale. The result is therefore the newest known constituent set.
    """
    path = Path(path)
    if not path.exists():
        return [], {"source": str(path), "asof": None, "count": 0, "fallback": "missing-pit"}
    rows = list(csv.DictReader(path.open()))
    rows = [r for r in rows if r.get("index") == "SET100" and r.get("symbol")]
    if not rows:
        return [], {"source": str(path), "asof": None, "count": 0, "fallback": "empty-pit"}
    valid_tos = [d for d in (_iso_date(r.get("valid_to")) for r in rows) if d]
    requested = asof or date.today()
    if isinstance(requested, str):
        requested = _iso_date(requested) or date.today()
    asof_date = min(requested, max(valid_tos)) if valid_tos else requested
    symbols = set()
    for r in rows:
        start = _iso_date(r.get("valid_from"))
        end = _iso_date(r.get("valid_to"))
        if start and start <= asof_date and (end is None or end >= asof_date):
            symbols.add(r["symbol"].strip())
    out = sorted(s for s in symbols if s)
    return out, {
        "source": str(path), "asof": asof_date.isoformat(), "count": len(out),
        "fallback": None if out else "no-current-rows",
    }


def load_research_panel_stocks(path=STOCK_PANEL_DIR, max_stale_days=14):
    """Additional actively updated stock tickers in the daily research panel.

    The scoring panel is a survivorship-biased research universe and can lag
    formal index membership by a few names (for example current open positions
    may still be present there). Union those file-backed tickers with current
    SET100 membership so collection covers the evidence universe actually in
    use. Tickers whose daily file stopped updating are excluded — they are
    usually delisted/suspended and otherwise become permanent Yahoo 404 noise.
    The directory is gitignored runtime data, so absence is not an error.
    """
    path = Path(path)
    if not path.exists():
        return [], []
    active, stale = [], []
    today = date.today()
    for f in sorted(path.glob("*.csv")):
        if not f.stem or f.stem in PANEL_INDEX_TICKERS:
            continue
        last_date = None
        try:
            with f.open() as fh:
                for row in csv.DictReader(fh):
                    if row.get("date"):
                        last_date = row["date"]
        except (OSError, csv.Error):
            stale.append(f.stem)
            continue
        d = _iso_date(last_date)
        if d and (today - d) <= timedelta(days=max_stale_days):
            active.append(f.stem)
        else:
            stale.append(f.stem)
    return active, stale


def load_watchlist(path=WATCHLIST_FILE):
    """Tracked watchlist of pump-and-dump suspect tickers (plain names, one
    per line, '#' comments). Curated from the manipulation catalog — see
    card report-win-manipulation-study / DEV-3208. Missing file is fine."""
    path = Path(path)
    if not path.exists():
        return []
    out = []
    for line in path.read_text().splitlines():
        s = line.split("#", 1)[0].strip().upper()
        if s:
            out.append(s)
    return out


def default_symbols():
    pit_stocks, coverage = load_current_set100()
    if not pit_stocks:
        pit_stocks = LEGACY_SET50
        coverage["fallback"] = coverage.get("fallback") or "legacy-set50"
    panel_stocks, stale_panel_stocks = load_research_panel_stocks()
    watchlist = load_watchlist()
    stocks = sorted(set(pit_stocks) | set(panel_stocks) | set(watchlist))
    coverage["pit_count"] = len(pit_stocks)
    coverage["research_panel_count"] = len(panel_stocks)
    coverage["research_panel_only"] = sorted(set(panel_stocks) - set(pit_stocks))
    coverage["research_panel_stale_excluded"] = stale_panel_stocks
    coverage["watchlist_count"] = len(watchlist)
    coverage["watchlist_only"] = sorted(set(watchlist) - set(pit_stocks) - set(panel_stocks))
    coverage["count"] = len(stocks)
    symbols = list(REFERENCE_SYMBOLS) + [f"{s}.BK" for s in stocks]
    deduped = list(dict.fromkeys(symbols))
    return deduped, coverage


def fetch_chart(symbol, interval, days):
    p2 = int(time.time()) + 3600
    p1 = p2 - days * 86400
    sym = urllib.parse.quote(symbol)
    url = (f"https://query1.finance.yahoo.com/v8/finance/chart/{sym}"
           f"?period1={p1}&period2={p2}&interval={interval}")
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=30) as r:
        d = json.loads(r.read())
    err = (d.get("chart") or {}).get("error")
    if err:
        raise RuntimeError(str(err)[:180])
    result = ((d.get("chart") or {}).get("result") or [None])[0]
    if not result:
        return [], {}
    ts = result.get("timestamp") or []
    q = result["indicators"]["quote"][0]
    out = []
    volumes = q.get("volume") or [0] * len(ts)
    for i, t in enumerate(ts):
        try:
            o, h, l, c = (q[k][i] for k in ("open", "high", "low", "close"))
        except (KeyError, IndexError, TypeError):
            continue
        if c is None:
            continue
        out.append([int(t), o if o is not None else c,
                    h if h is not None else c, l if l is not None else c,
                    c, volumes[i] or 0])
    return out, result.get("meta") or {}


def fetch_bars(symbol, interval, days):
    return fetch_chart(symbol, interval, days)[0]


def merge_csv(path, rows):
    existing = set()
    if path.exists():
        with path.open() as f:
            for r in csv.reader(f):
                if r and r[0] != "ts":
                    existing.add(r[0])
    new = [r for r in rows if str(r[0]) not in existing]
    path.parent.mkdir(parents=True, exist_ok=True)
    newfile = not path.exists() or path.stat().st_size == 0
    with path.open("a", newline="") as f:
        w = csv.writer(f)
        if newfile:
            w.writerow(["ts", "open", "high", "low", "close", "volume"])
        w.writerows(new)
    total = 0
    with path.open() as f:
        total = max(0, sum(1 for _ in f) - 1)
    return len(new), total


def extract_quote(meta):
    return {dst: meta.get(src) for src, dst in META_MAP.items()}


def infer_day_open(rows, meta):
    if not rows:
        return None
    try:
        offset = int(meta.get("gmtoffset") or 0)
    except (TypeError, ValueError):
        offset = 0

    def daykey(ts):
        return datetime.fromtimestamp(int(ts) + offset, timezone.utc).date()

    target = daykey(rows[-1][0])
    for row in rows:
        if daykey(row[0]) == target:
            return row[1]
    return None


def one(symbol, interval, outdir):
    days = INTERVAL_DAYS[interval]
    rows, meta = fetch_chart(symbol, interval, days)
    path = Path(outdir) / f"{safe_symbol(symbol)}_{interval}.csv"
    added, total = merge_csv(path, rows)
    first = datetime.fromtimestamp(rows[0][0], timezone.utc).isoformat() if rows else None
    last = datetime.fromtimestamp(rows[-1][0], timezone.utc).isoformat() if rows else None
    return {"symbol": symbol, "interval": interval, "rows_fetched": len(rows),
            "rows_added": added, "rows_total": total, "first_ts": first,
            "last_ts": last, "first_bar_open": rows[0][1] if rows else None,
            "last_bar_close": rows[-1][4] if rows else None,
            "day_open": infer_day_open(rows, meta),
            "quote": extract_quote(meta), "path": str(path)}


def append_dedupe_csv(path, fieldnames, rows, key_fields):
    path = Path(path)
    existing = set()
    existing_rows = []
    existing_fields = None
    if path.exists():
        with path.open() as f:
            reader = csv.DictReader(f)
            existing_fields = reader.fieldnames
            for r in reader:
                existing_rows.append(dict(r))
                existing.add(tuple(str(r.get(k, "")) for k in key_fields))
    new = []
    for row in rows:
        key = tuple(str(row.get(k, "")) for k in key_fields)
        if key not in existing:
            new.append(row)
            existing.add(key)
    path.parent.mkdir(parents=True, exist_ok=True)
    if existing_fields and list(existing_fields) != list(fieldnames):
        with path.open("w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore")
            w.writeheader()
            w.writerows(existing_rows + new)
        return len(new), path
    newfile = not path.exists() or path.stat().st_size == 0
    with path.open("a", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore")
        if newfile:
            w.writeheader()
        w.writerows(new)
    return len(new), path


def quote_snapshots(outdir, results, collected_at):
    best = {}
    for r in results:
        if r.get("error") or not r.get("rows_fetched"):
            continue
        sym = r["symbol"]
        pri = INTERVAL_PRIORITY.get(r["interval"], 99)
        if sym not in best or pri < best[sym][0]:
            best[sym] = (pri, r)
    rows = []
    for sym in sorted(best):
        r = best[sym][1]
        row = {"collected_at": collected_at, "symbol": sym,
               "source_interval": r["interval"],
               "rows_fetched": r.get("rows_fetched"),
               "rows_added": r.get("rows_added"),
               "rows_total": r.get("rows_total"),
               "first_ts": r.get("first_ts"), "last_ts": r.get("last_ts"),
               "first_bar_open": r.get("first_bar_open"),
               "last_bar_close": r.get("last_bar_close"),
               "day_open": r.get("day_open")}
        row.update(r.get("quote") or {})
        rows.append(row)
    added, path = append_dedupe_csv(
        Path(outdir) / "_quote_snapshots.csv", QUOTE_FIELDS, rows,
        ["collected_at", "symbol"])
    return rows, {"path": str(path), "rows": len(rows), "added": added}


def _float_or_none(x):
    try:
        if x is None or x == "":
            return None
        return float(x)
    except (TypeError, ValueError):
        return None


def market_summary(outdir, quote_rows, results, coverage, collected_at, universe_name):
    equities = [r for r in quote_rows
                if r.get("instrument_type") == "EQUITY"
                and r.get("symbol") not in REFERENCE_SYMBOLS]
    changes = []
    for r in equities:
        chg = _float_or_none(r.get("fullday_change_percent"))
        if chg is None:
            chg = _float_or_none(r.get("regular_market_change_percent"))
        if chg is not None:
            changes.append((r["symbol"], chg, r))
    up = sum(1 for _, c, _ in changes if c > 0.05)
    down = sum(1 for _, c, _ in changes if c < -0.05)
    flat = len(changes) - up - down
    vals = [c for _, c, _ in changes]
    total_volume = sum(int(_float_or_none(r.get("regular_market_volume")) or 0)
                       for _, _, r in changes)
    ordered = sorted(changes, key=lambda x: x[1], reverse=True)
    def brief(row):
        sym, chg, r = row
        return {"symbol": sym, "change_pct": round(chg, 3),
                "price": r.get("regular_market_price"),
                "volume": r.get("regular_market_volume")}
    index_rows = [r for r in quote_rows if r.get("instrument_type") == "INDEX"
                  or r.get("symbol") in REFERENCE_SYMBOLS]
    symbols_attempted = len({r.get("symbol") for r in results})
    expected_symbols = int(coverage.get("count") or 0) + len(REFERENCE_SYMBOLS)
    summary = {
        "collected_at": collected_at,
        "universe": universe_name,
        "universe_asof": coverage.get("asof"),
        "universe_source": coverage.get("source"),
        "universe_fallback": coverage.get("fallback"),
        "symbols_attempted": symbols_attempted,
        "series_attempted": len(results),
        "series_ok": sum(1 for r in results if not r.get("error") and r.get("rows_fetched")),
        "errors": sum(1 for r in results if r.get("error")),
        "expected_symbols": expected_symbols,
        "partial_universe": symbols_attempted < expected_symbols,
        "equity_quotes": len(equities),
        "up": up, "down": down, "flat": flat,
        "mean_change_pct": round(statistics.fmean(vals), 4) if vals else None,
        "median_change_pct": round(statistics.median(vals), 4) if vals else None,
        "total_volume": total_volume,
        "top_gainers": [brief(x) for x in ordered[:10]],
        "top_losers": [brief(x) for x in ordered[-10:][::-1]],
        "index_quotes": [
            {"symbol": r.get("symbol"), "price": r.get("regular_market_price"),
             "change_pct": r.get("fullday_change_percent"),
             "day_high": r.get("regular_market_day_high"),
             "day_low": r.get("regular_market_day_low"),
             "previous_close": r.get("previous_close")}
            for r in sorted(index_rows, key=lambda x: x.get("symbol") or "")
        ],
        "error_symbols": sorted({r.get("symbol") for r in results if r.get("error")}),
    }
    out_json = Path(outdir) / "_market_summary.json"
    out_json.write_text(json.dumps(summary, indent=2) + "\n")
    row = {k: summary.get(k) for k in MARKET_SUMMARY_FIELDS}
    added, csv_path = append_dedupe_csv(
        Path(outdir) / "_market_summary.csv", MARKET_SUMMARY_FIELDS, [row],
        ["collected_at"])
    summary["csv_path"] = str(csv_path)
    summary["csv_rows_added"] = added
    return summary


def write_manifest(outdir, results, started, coverage, quote_info, summary):
    compact_results = []
    for r in results:
        row = {k: v for k, v in r.items() if k != "quote"}
        compact_results.append(row)
    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "started_at": started,
        "source": "yahoo chart API",
        "schema": "ts,open,high,low,close,volume; ts epoch seconds UTC",
        "universe": coverage,
        "quote_snapshots": quote_info,
        "market_summary": {
            "path": str(Path(outdir) / "_market_summary.json"),
            "up": summary.get("up"), "down": summary.get("down"),
            "flat": summary.get("flat"),
            "median_change_pct": summary.get("median_change_pct"),
        },
        "results": compact_results,
        "errors": [r for r in compact_results if r.get("error")],
        "series_ok": sum(1 for r in compact_results if not r.get("error") and r.get("rows_fetched")),
        "series_attempted": len(compact_results),
    }
    path = Path(outdir) / "_manifest.json"
    path.write_text(json.dumps(payload, indent=2) + "\n")
    return payload


def main():
    symbols_default, coverage = default_symbols()
    ap = argparse.ArgumentParser()
    ap.add_argument("--outdir", default=str(DEFAULT_OUT))
    ap.add_argument("--symbols", default=",".join(symbols_default),
                    help="comma-separated Yahoo symbols")
    ap.add_argument("--intervals", default="5m,15m,1h")
    ap.add_argument("--sleep", type=float, default=0.12)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    symbols = [s.strip() for s in args.symbols.split(",") if s.strip()]
    intervals = [s.strip() for s in args.intervals.split(",") if s.strip()]
    bad_iv = [iv for iv in intervals if iv not in INTERVAL_DAYS]
    if bad_iv:
        raise SystemExit(f"unsupported intervals: {bad_iv}; choose {sorted(INTERVAL_DAYS)}")
    Path(args.outdir).mkdir(parents=True, exist_ok=True)
    started = datetime.now(timezone.utc).isoformat(timespec="seconds")
    collected_at = started
    results = []
    for sym in symbols:
        for iv in intervals:
            if args.dry_run:
                results.append({"symbol": sym, "interval": iv, "dry_run": True})
                continue
            try:
                res = one(sym, iv, args.outdir)
                print(f"{sym} {iv}: +{res['rows_added']} / total {res['rows_total']}")
            except Exception as e:
                res = {"symbol": sym, "interval": iv, "error": str(e)[:240]}
                print(f"{sym} {iv}: ERROR {res['error']}", file=sys.stderr)
            results.append(res)
            time.sleep(args.sleep)
    if args.dry_run:
        quote_rows, quote_info = [], {"path": None, "rows": 0, "added": 0}
        summary = {"up": None, "down": None, "flat": None, "median_change_pct": None}
    else:
        quote_rows, quote_info = quote_snapshots(args.outdir, results, collected_at)
        summary = market_summary(args.outdir, quote_rows, results, coverage,
                                 collected_at, "SET100" if coverage.get("count") != len(LEGACY_SET50) else "legacy-SET50-fallback")
    payload = write_manifest(args.outdir, results, started, coverage, quote_info, summary)
    print(json.dumps({"series_ok": payload["series_ok"],
                      "series_attempted": payload["series_attempted"],
                      "symbols_attempted": len(symbols),
                      "universe_count": coverage.get("count"),
                      "universe_asof": coverage.get("asof"),
                      "quote_rows": quote_info.get("rows"),
                      "market_up": summary.get("up"),
                      "market_down": summary.get("down"),
                      "errors": len(payload["errors"]),
                      "outdir": args.outdir}, indent=2))
    return 1 if payload["errors"] and payload["series_ok"] == 0 else 0


if __name__ == "__main__":
    raise SystemExit(main())
