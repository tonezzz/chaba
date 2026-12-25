#!/usr/bin/env python3
"""TFEX SET50 options chain + per-series history collector.

Card tfex-options-chain-collect (OPS-3368 follow-up to the OPS-3357
feasibility probe, docs/reports/set-options-feasibility-2026-12-25.md):
extends the experiments/chirp-market-pilot/fetch_tfex_s50.py
session-cookie + x-client-uuid pattern into a daily collector for the
Trading Strategy Evaluation Program vol-premium/VRP work.

Endpoints (all public; warmed session cookies + x-client-uuid header):
  GET /api/set/tfex/marketlist/TXI_O/options-trading
      -> full SET50 options chain snapshot: all contract months,
         strikes, C/P, volume, OI, ATM flag, and per-contract
         Greeks (delta/gamma/theta/vega) + IV
  GET /api/set/tfex/series-search/series
      -> every enumerated TFEX series incl. inactive ones. Used instead
         of active-series because it is a strict superset in ONE call
         (active-series ignores its filter params anyway) and exposes
         first/lastTradingDate + the active flag needed for delta math.
  GET /api/set/tfex/series/{SYM}/historical-trading?fromDate&toDate
      -> per-series EOD OHLCV + settlement + volume + OI for options
         AND futures (DD/MM/YYYY dates; rows newest-first).

Retention is a ~2y ROLLING window (floor ~2024-12-25 measured
2026-12-25): expired series keep serving their remaining history, and
series-search only enumerates recent listings (~1y of expiries). This
collector IS the archive — every day not collected is a day the window
loses forever.

Daily flow (job tfex-options-collect, tony-dell, ~18:40 ICT):
  1. chain snapshot -> <date>/chain.json (skip-if-exists)
  2. enumerate SET50_OEC/OEP option series + SET50_FC futures
  3. per series: fetch rows since state.last_date (first run: since
     listing, bounded by the retention floor) -> merge/dedupe into
     series/{SYM}.jsonl + dated delta <date>/series/{SYM}.jsonl
  4. rebuild SET50 futures front-month continuous (max-volume roll,
     same rule as fetch_tfex_s50.py) -> s50_front_month.csv
  5. manifest.json written LAST = completion marker. A manifest with
     recorded errors does NOT block a same-day re-run (self-healing);
     only a clean manifest skips.

Expired series are fetched once then marked complete — they never
receive new rows, so steady-state cost is ~166 calls/day (160 active
option series + 6 active futures as of 2026-12-25). First run also
backfills the ~276 still-enumerated expired option series and 6
expired futures contracts (~450 calls total, once).

Output (all gitignored runtime data):
  <out>/state.json                     per-series last_date/complete
  <out>/series/{SYM}.jsonl             accumulated option history
  <out>/futures/{SYM}.jsonl            accumulated futures history
  <out>/s50_front_month.csv            continuous front-month
  <out>/<YYYY-MM-DD>/chain.json        raw chain snapshot
  <out>/<YYYY-MM-DD>/series/{SYM}.jsonl   option rows appended that run
  <out>/<YYYY-MM-DD>/futures/{SYM}.jsonl  futures rows appended that run
  <out>/<YYYY-MM-DD>/s50_front_month.csv  dated copy of the rebuild
  <out>/<YYYY-MM-DD>/manifest.json     run summary (written last)

Research data collection only — no alerts or trading action.

Run:
    python3 experiments/trading-strategy-eval/collect_tfex_options.py \
        [--out DIR] [--force] [--sleep 0.35] [--max-series N] [--symbols A,B]
"""
import argparse
import csv
import http.cookiejar
import json
import sys
import time
import urllib.error
import urllib.request
import uuid
from datetime import date, datetime, timedelta
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent.parent
DEFAULT_OUT = (REPO / "experiments" / "gold-thb-usd-causality" / "data"
               / "tfex" / "options")

BASE = "https://www.tfex.co.th"
PAGE = ("/en/market-data/historical-data/"
        "trading-statistics-by-series")
SERIES_SEARCH = "/api/set/tfex/series-search/series"
CHAIN_PATH = "/api/set/tfex/marketlist/TXI_O/options-trading"
HIST_PATH = "/api/set/tfex/series/{sym}/historical-trading"

# instrumentIds we collect: SET50 index options (calls+puts) and the
# SET50 futures underlying leg.
OPTION_INSTRUMENTS = {"SET50_OEC", "SET50_OEP"}
FUTURES_INSTRUMENTS = {"SET50_FC"}

UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0 Safari/537.36")
MAX_ATTEMPTS = 3
# API retention floor measured 2024-12-25 (OPS-3357); start a few days
# earlier so a boundary-off-by-one cannot clip the oldest rows.
RETENTION_FLOOR = date(2024, 12, 20)
# Ignore expired series whose last trading day is older than this —
# their data has already rolled out of the ~2y window anyway.
EXPIRED_MAX_AGE_DAYS = 800


def make_opener() -> urllib.request.OpenerDirector:
    jar = http.cookiejar.CookieJar()
    return urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))


def session() -> tuple[urllib.request.OpenerDirector, dict]:
    """Warm cookies from the historical-data page; add API headers."""
    op = make_opener()
    req = urllib.request.Request(BASE + PAGE, headers={"User-Agent": UA})
    op.open(req, timeout=30).read()
    h = {"User-Agent": UA, "Accept": "application/json",
         "Referer": BASE + PAGE, "x-client-uuid": str(uuid.uuid4())}
    return op, h


def get_json(op, h: dict, path: str):
    """GET with retry/backoff — the API 429s under polite-but-dense
    polling (same pattern as fetch_tfex_s50.py)."""
    last_err = None
    for i in range(MAX_ATTEMPTS):
        try:
            r = op.open(urllib.request.Request(BASE + path, headers=h),
                        timeout=30)
            return json.loads(r.read().decode())
        except urllib.error.HTTPError as e:
            last_err = e
            if e.code == 429 and i < MAX_ATTEMPTS - 1:
                time.sleep(5 * (i + 1))
                continue
            raise
        except Exception as e:  # noqa: BLE001 - transport/parse retry
            last_err = e
            if i < MAX_ATTEMPTS - 1:
                time.sleep(2)
                continue
            raise
    raise RuntimeError(f"unreachable: {last_err}")


def ddmmyyyy(d: date) -> str:
    return d.strftime("%d/%m/%Y")


def parse_iso(s) -> date | None:
    s = (s or "")[:10]
    try:
        return date.fromisoformat(s)
    except ValueError:
        return None


def list_series(op, h: dict) -> dict:
    """All enumerated TFEX series -> {symbol: meta} for our instrumentIds."""
    d = get_json(op, h, SERIES_SEARCH)
    arr = d.get("series", d if isinstance(d, list) else [])
    out = {}
    for s in arr:
        iid = s.get("instrumentId")
        if iid in OPTION_INSTRUMENTS or iid in FUTURES_INSTRUMENTS:
            out[s["symbol"]] = {
                "instrument_id": iid,
                "active": bool(s.get("active")),
                "first_trading": (s.get("firstTradingDate") or "")[:10],
                "last_trading": (s.get("lastTradingDate") or "")[:10],
                "contract_month": s.get("contractMonth") or "",
                "options_type": s.get("optionsType") or "",
                "strike": s.get("strikePrice"),
            }
    return out


def fetch_history(op, h: dict, sym: str, frm: date, to: date) -> list:
    d = get_json(op, h, HIST_PATH.format(sym=sym)
                 + f"?fromDate={ddmmyyyy(frm)}&toDate={ddmmyyyy(to)}")
    return d.get("data", []) if isinstance(d, dict) else []


def norm_row(r: dict) -> dict | None:
    """Normalize one historical-trading row to a compact JSONL record."""
    d = parse_iso(r.get("date"))
    sym = r.get("symbol")
    if d is None or not sym:
        return None
    return {
        "date": d.isoformat(), "symbol": sym,
        "open": r.get("open"), "high": r.get("high"), "low": r.get("low"),
        "close": r.get("close"), "average": r.get("average"),
        "settlement_price": r.get("settlementPrice"),
        "change": r.get("change"), "pct_change": r.get("percentChange"),
        "volume": r.get("totalVolume"), "oi": r.get("oi"),
    }


def load_jsonl(path: Path) -> dict:
    """{date: row} for a series file (empty if absent)."""
    rows = {}
    if path.exists():
        for line in path.read_text().splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                r = json.loads(line)
            except json.JSONDecodeError:
                continue
            if r.get("date"):
                rows[r["date"]] = r
    return rows


def write_jsonl(path: Path, rows_by_date: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    with tmp.open("w", encoding="utf-8") as fh:
        for k in sorted(rows_by_date):
            fh.write(json.dumps(rows_by_date[k], separators=(",", ":"))
                     + "\n")
    tmp.replace(path)


def merge_write_jsonl(path: Path, new_rows: list) -> int:
    """Merge new rows into the accumulated file, dedupe by date, keep
    date-sorted order. Returns number of rows actually added."""
    existing = load_jsonl(path)
    added = 0
    for r in new_rows:
        if r["date"] not in existing:
            existing[r["date"]] = r
            added += 1
    if added:
        write_jsonl(path, existing)
    return added


def load_state(path: Path) -> dict:
    if path.exists():
        try:
            return json.loads(path.read_text())
        except json.JSONDecodeError:
            pass
    return {"options": {}, "futures": {}}


def save_state(path: Path, state: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(state, indent=1, sort_keys=True))
    tmp.replace(path)


def chain_stats(chain: dict) -> dict:
    """Compact manifest stats for a raw options-trading payload."""
    months, strikes, symbols = 0, 0, set()
    atm = None
    for inst in chain.get("instruments", []):
        if atm is None:
            atm = inst.get("atTheMoney")
        for cm in inst.get("contractMonths", []):
            months += 1
            for row in cm.get("callPutList", []):
                strikes += 1
                for side in ("call", "put"):
                    c = row.get(side) or {}
                    if c.get("symbol"):
                        symbols.add(c["symbol"])
    return {
        "trading_date": (chain.get("tradingDate") or "")[:10],
        "market_status": chain.get("marketStatus"),
        "at_the_money": atm,
        "contract_months": months,
        "strike_rows": strikes,
        "contracts": len(symbols),
    }


def build_front_month(out: Path) -> tuple[int, str, str]:
    """Rebuild the SET50 futures front-month continuous series from the
    accumulated per-contract files — max totalVolume per date wins
    (same roll rule as fetch_tfex_s50.py). Returns (rows, first, last)."""
    by_date = {}
    fdir = out / "futures"
    if fdir.is_dir():
        for p in sorted(fdir.glob("*.jsonl")):
            for r in load_jsonl(p).values():
                vol = r.get("volume") or 0
                cur = by_date.get(r["date"])
                if cur is None or vol > (cur.get("volume") or 0):
                    by_date[r["date"]] = r
    rows = [by_date[k] for k in sorted(by_date)]
    fields = ["date", "symbol", "open", "high", "low", "close",
              "settlement_price", "volume"]
    dest = out / "s50_front_month.csv"
    dest.parent.mkdir(parents=True, exist_ok=True)
    with dest.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k) for k in fields})
    if rows:
        return len(rows), rows[0]["date"], rows[-1]["date"]
    return 0, "", ""


def collect_series(op, h: dict, args, out: Path, state: dict,
                   kind: str, meta: dict, dated_dir: Path,
                   manifest: dict) -> None:
    """Delta-collect one kind ('options'|'futures') of series."""
    today = date.today()
    today_iso = today.isoformat()
    section = state.setdefault(kind, {})
    acc_dir = out / ("series" if kind == "options" else "futures")
    dated_sub = "series" if kind == "options" else "futures"
    stats = {"due": 0, "fetched": 0, "rows_appended": 0, "errors": {}}
    for sym in sorted(meta):
        if args.symbols and sym not in args.symbols:
            continue
        if args.max_series and stats["due"] >= args.max_series:
            break
        m = meta[sym]
        st = section.get(sym, {})
        last_trading = parse_iso(m.get("last_trading"))
        # already completed: covered through the last trading day
        if (st.get("complete") or
                (st.get("last_date") and m.get("last_trading") and
                 st["last_date"] >= m["last_trading"])):
            continue
        # skip long-dead expired series (data already rolled out)
        if (not m.get("active") and last_trading and
                (today - last_trading).days > EXPIRED_MAX_AGE_DAYS and
                not st.get("last_date")):
            continue
        stats["due"] += 1
        # fromDate: day before last seen (inclusive overlap, dedupe
        # handles it) else listing date bounded by retention floor.
        if st.get("last_date"):
            frm = date.fromisoformat(st["last_date"]) - timedelta(days=1)
        else:
            frm = parse_iso(m.get("first_trading")) or RETENTION_FLOOR
            if frm < RETENTION_FLOOR:
                frm = RETENTION_FLOOR
        try:
            raw = fetch_history(op, h, sym, frm, today)
        except Exception as e:  # noqa: BLE001 - record, continue series
            stats["errors"][sym] = str(e)[:200]
            time.sleep(args.sleep)
            continue
        time.sleep(args.sleep)
        new_rows = [nr for nr in (norm_row(r) for r in raw) if nr]
        acc_path = acc_dir / f"{sym}.jsonl"
        added = merge_write_jsonl(acc_path, new_rows)
        # dated delta: rows newer than the previous watermark (on a
        # first run that is the whole backfill — the dated dir is the
        # per-run audit, the accumulated files are the archive).
        watermark = st.get("last_date") or ""
        delta_rows = [r for r in new_rows if r["date"] > watermark]
        if delta_rows:
            dpath = dated_dir / dated_sub / f"{sym}.jsonl"
            merged = load_jsonl(dpath)
            for r in delta_rows:
                merged[r["date"]] = r
            write_jsonl(dpath, merged)
        all_dates = sorted(load_jsonl(acc_path))
        last_date = all_dates[-1] if all_dates else st.get("last_date")
        # complete once an expired series is covered through its last
        # trading day; an expired series the API answers empty for is
        # done too (its data already rolled out of retention).
        complete = bool(last_trading and last_date
                        and last_date >= m.get("last_trading", ""))
        if (not complete and not new_rows and last_trading
                and iso(last_trading) < today_iso
                and not st.get("last_date")):
            complete = True
        section[sym] = {
            "last_date": last_date,
            "rows": len(all_dates),
            "complete": complete,
            "instrument_id": m.get("instrument_id"),
            "last_trading": m.get("last_trading"),
        }
        stats["fetched"] += 1
        stats["rows_appended"] += added
    manifest[kind] = stats


def iso(d: date) -> str:
    return d.isoformat()


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    ap.add_argument("--force", action="store_true",
                    help="ignore skip-if-exists and refetch the chain")
    ap.add_argument("--sleep", type=float, default=0.35,
                    help="seconds between API calls (politeness)")
    ap.add_argument("--max-series", type=int, default=0,
                    help="cap series processed per kind (smoke tests)")
    ap.add_argument("--symbols", default="",
                    help="comma-separated symbol allowlist")
    ap.add_argument("--no-futures", action="store_true",
                    help="skip the SET50 futures leg")
    args = ap.parse_args()
    args.symbols = {s for s in args.symbols.split(",") if s}

    out = args.out
    today_str = date.today().isoformat()
    dated_dir = out / today_str
    manifest_path = dated_dir / "manifest.json"

    if manifest_path.exists() and not args.force:
        try:
            prev = json.loads(manifest_path.read_text())
            errs = sum(len((prev.get(k) or {}).get("errors") or {})
                       for k in ("options", "futures"))
            if errs == 0:
                print(f"{today_str}: manifest exists and clean — skip "
                      f"(use --force to redo)")
                return 0
            print(f"{today_str}: manifest exists with {errs} errors — "
                  f"re-running to self-heal")
        except json.JSONDecodeError:
            pass

    state_path = out / "state.json"
    state = load_state(state_path)
    manifest = {"date": today_str,
                "fetched_at": datetime.now().isoformat(timespec="seconds"),
                "job": "tfex-options-collect"}

    op, h = session()

    # 1. chain snapshot (one call, ~190KB)
    chain_path = dated_dir / "chain.json"
    if chain_path.exists() and not args.force:
        try:
            chain = json.loads(chain_path.read_text())
            manifest["chain"] = {"status": "cached", **chain_stats(chain)}
        except json.JSONDecodeError:
            manifest["chain"] = {"status": "unreadable-cache"}
    else:
        try:
            chain = get_json(op, h, CHAIN_PATH)
            dated_dir.mkdir(parents=True, exist_ok=True)
            tmp = chain_path.with_name(chain_path.name + ".tmp")
            tmp.write_text(json.dumps(chain))
            tmp.replace(chain_path)
            manifest["chain"] = {"status": "ok", **chain_stats(chain)}
        except Exception as e:  # noqa: BLE001 - record, keep collecting
            manifest["chain"] = {"status": "error", "error": str(e)[:200]}
        time.sleep(args.sleep)

    # 2. enumerate series
    try:
        meta = list_series(op, h)
    except Exception as e:  # noqa: BLE001
        print(f"series-search failed: {e}", file=sys.stderr)
        manifest["fatal"] = f"series-search: {e}"
        dated_dir.mkdir(parents=True, exist_ok=True)
        manifest_path.write_text(json.dumps(manifest, indent=1))
        return 1
    options = {s: m for s, m in meta.items()
               if m["instrument_id"] in OPTION_INSTRUMENTS}
    futures = {s: m for s, m in meta.items()
               if m["instrument_id"] in FUTURES_INSTRUMENTS}
    print(f"enumerated: {len(options)} option series "
          f"({sum(1 for m in options.values() if m['active'])} active), "
          f"{len(futures)} futures")

    # 3. per-series delta collection
    collect_series(op, h, args, out, state, "options", options,
                   dated_dir, manifest)
    if not args.no_futures:
        collect_series(op, h, args, out, state, "futures", futures,
                       dated_dir, manifest)

    # 4. rebuild front-month continuous (+ dated copy)
    n, first, last = build_front_month(out)
    src = out / "s50_front_month.csv"
    if src.exists():
        (dated_dir / "s50_front_month.csv").write_bytes(src.read_bytes())
    manifest["front_month"] = {"rows": n, "first": first, "last": last}

    # 5. persist state + manifest (manifest last = completion marker)
    save_state(state_path, state)
    dated_dir.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(json.dumps(manifest, indent=1, sort_keys=True))

    for kind in ("options", "futures"):
        s = manifest.get(kind) or {}
        print(f"{kind}: due={s.get('due', 0)} fetched={s.get('fetched', 0)} "
              f"rows+={s.get('rows_appended', 0)} "
              f"errors={len(s.get('errors') or {})}")
    print(f"front-month: {n} rows {first} -> {last}")
    print(f"manifest -> {manifest_path}")

    due = sum((manifest.get(k) or {}).get("due", 0)
              for k in ("options", "futures"))
    ok = sum((manifest.get(k) or {}).get("fetched", 0)
             for k in ("options", "futures"))
    return 0 if (due == 0 or ok > 0) else 1


if __name__ == "__main__":
    sys.exit(main())
