#!/usr/bin/env python3
"""Daily market-data collector for the gold/THB/USD causality lab.

Appends the latest daily bars to data/*.csv (dedupe by date, sorted).
Stdlib only — no yfinance/pandas needed.

Sources: Yahoo Finance chart API (no key required).

Series map (existing files keep their schema):
  xau_usd.csv  <- GC=F   (COMEX gold futures; original history is
                 Alpha Vantage XAU spot — seam documented in data/SEAM.md)
  usd_thb.csv  <- THB=X  (USD->THB, OHLC preserved)
  usd_eur.csv  <- 1/EURUSD=X (USD->EUR, matches AV FX_DAILY from=USD to=EUR)
  xag_usd.csv  <- SI=F   (COMEX silver futures)
  wti.csv      <- CL=F   (NYMEX WTI)
  brent.csv    <- BZ=F   (ICE Brent)

GC=F aux consumers (same shared fetch, card gold-gc-f-volume-refresh-
wire — the manual eval_vah_daily/gold-eval caches froze 2026-12-07 and
silently ungated paper_trade's oos-vol arm):
  gc_f_daily_vol.csv    <- GC=F  date,volume — paper_trade vol overlay
  gc_f_daily_ohlcv.csv  <- GC=F  date,o,h,l,c,volume — benchmark.py
                 sig_vah_daily + eval_vah_daily/jh_* fallbacks

FRED macro series (fredgraph.csv — no API key, daily frequency):
  real10y.csv      <- DFII10   (10Y TIPS real yield — gold's key driver)
  nominal10y.csv   <- DGS10    (10Y nominal Treasury)
  fedfunds.csv     <- DFF      (effective federal funds rate)
  breakeven10y.csv <- T10YIE   (10Y breakeven inflation)

First run for a missing file fetches full history (range=max).
Later runs fetch the last ~40 days and append.

Usage:
    python3 collect.py            # update all series
    python3 collect.py --dry-run  # print what would be appended
"""
import bisect
import csv
import json
import sys
import time
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).parent
DATA = ROOT / "data"
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) chaba-lab-collector"}

# file -> (yahoo symbol, columns, transform)
# transform: 'close' writes date,close ; 'ohlc' writes date,open,high,low,close
#            'inv_close' writes date,close of 1/price (USD->EUR convention)
SERIES = {
    "xau_usd.csv": ("GC=F", "close", None),
    # OHLC twin of xau_usd — opens feed --fill next-open backtests
    # (live/paper_trade.py). Same GC=F source; close col kept in sync.
    "xau_usd_ohlc.csv": ("GC=F", "ohlc", None),
    # GC=F volume + full OHLCV — same shared fetch (see GC_F_FILES).
    # vol: date,volume for paper_trade's vol5 overlay; ohlcv refreshes
    # the eval_vah_daily cache benchmark.py sig_vah_daily scores daily.
    "gc_f_daily_vol.csv": ("GC=F", "vol", None),
    "gc_f_daily_ohlcv.csv": ("GC=F", "ohlcv", None),
    "usd_thb.csv": ("THB=X", "ohlc", None),
    "usd_eur.csv": ("EURUSD=X", "inv_close", None),
    "xag_usd.csv": ("SI=F", "close", None),
    "wti.csv": ("CL=F", "close", None),
    "brent.csv": ("BZ=F", "close", None),
    "gld.csv": ("GLD", "close", None),       # SPDR gold ETF — flow proxy
    "dxy.csv": ("DX-Y.NYB", "close", None),  # ICE dollar index
    "vix.csv": ("^VIX", "close", None),      # equity risk sentiment
    "zq.csv": ("ZQ=F", "close", None),       # fed funds futures -> policy path
    "gdx.csv": ("GDX", "close", None),       # gold miners ETF -> leverage gauge
    "spx.csv": ("^GSPC", "close", None),     # S&P 500 -> risk benchmark
    "hg.csv": ("HG=F", "close", None),       # copper -> growth proxy
}

BOOTSTRAP_DAYS = 365 * 12  # ~12y for new files (covers 2014+ aligned range)
GAP_DAYS = 10              # calendar-day hole inside a series -> backfill

# file -> FRED series id (fredgraph.csv, no key required)
FRED_SERIES = {
    "real10y.csv": "DFII10",
    "nominal10y.csv": "DGS10",
    "fedfunds.csv": "DFF",
    "breakeven10y.csv": "T10YIE",
    "fed_balance.csv": "WALCL",             # Fed balance sheet (weekly)
    "dgs2.csv": "DGS2",                      # 2y nominal -> 2s10s curve
    "dfii5.csv": "DFII5",                    # 5y TIPS real yield
    "t5yie.csv": "T5YIE",                    # 5y breakeven inflation
}


def _fetch_chunk(symbol, p1, p2):
    url = ("https://query1.finance.yahoo.com/v8/finance/chart/"
           + urllib.parse.quote(symbol) + "?interval=1d"
           + f"&period1={p1}&period2={p2}")
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=30) as r:
        payload = json.load(r)
    result = payload["chart"]["result"][0]
    ts = result["timestamp"]
    q = result["indicators"]["quote"][0]
    vols = q.get("volume") or []
    out = {}
    for i, t in enumerate(ts):
        c = q["close"][i]
        if c is None:
            continue
        dt = datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%d")
        out[dt] = {
            "o": q["open"][i], "h": q["high"][i],
            "l": q["low"][i], "c": c,
            "v": vols[i] if i < len(vols) else None,
        }
    return out


def fetch_bars(symbol, days=None, since=None):
    """Return {date: {o,h,l,c,v}} for daily bars, or raise.

    days: lookback window in days (recent catch-up).
    since: 'YYYY-MM-DD' for deep bootstrap history — fetched in
    ~1-year chunks because Yahoo downsamples long ranges to monthly.
    """
    if since:
        p1 = int(datetime.fromisoformat(since).replace(
            tzinfo=timezone.utc).timestamp())
        p2 = int(datetime.now(timezone.utc).timestamp()) + 86400
        out = _fetch_chunk(symbol, p1, p2)
        # Yahoo downsamples very long ranges to monthly — detect and
        # retry in yearly chunks if every date is month-start.
        if out and all(d.endswith("-01") for d in out):
            out = {}
            cursor = datetime.fromisoformat(since).replace(
                tzinfo=timezone.utc)
            end = datetime.now(timezone.utc)
            while cursor < end:
                nxt = min(cursor.replace(year=cursor.year + 1), end)
                out.update(_fetch_chunk(
                    symbol, int(cursor.timestamp()),
                    int(nxt.timestamp()) + 86400))
                cursor = nxt
                time.sleep(0.3)
        return out
    p1 = int((datetime.now(timezone.utc).timestamp()) - days * 86400)
    return _fetch_chunk(symbol, p1, int(time.time()) + 86400)


def fetch_fred(series_id):
    """Return {date: value} for a FRED series via fredgraph.csv.

    Uses requests when available — FRED's CDN tarpit-drops stdlib
    urllib TLS fingerprints (connects, then stalls forever).
    """
    url = ("https://fred.stlouisfed.org/graph/fredgraph.csv?id="
           + urllib.parse.quote(series_id))
    try:
        import requests
        text = requests.get(url, headers=UA, timeout=30).text
    except ImportError:
        req = urllib.request.Request(url, headers=UA)
        with urllib.request.urlopen(req, timeout=30) as r:
            text = r.read().decode("utf-8", "replace")
    out = {}
    for line in text.splitlines()[1:]:
        parts = line.split(",")
        if len(parts) < 2 or parts[1] in ("", "."):
            continue
        try:
            out[parts[0]] = float(parts[1])
        except ValueError:
            continue
    return out


def merge_fred(fname, dry=False):
    sid = FRED_SERIES[fname]
    path = DATA / fname
    header, existing = load_csv(path)
    last = max(existing) if existing else None
    bars = fetch_fred(sid)
    # merge the full fetched history, not just >last: fredgraph returns
    # everything anyway, and this self-heals internal holes + revisions
    rows = dict(existing)
    added = revised = 0
    for d in sorted(bars):
        val = [f"{bars[d]:.4f}".rstrip("0").rstrip(".")]
        if d not in rows:
            added += 1
        elif rows[d] != val:
            revised += 1
        rows[d] = val
    status = "DRY " if dry else ""
    print(f"{status}{fname}: FRED {sid} last={last} fetched={len(bars)} "
          f"added={added} revised={revised} total={len(rows)}")
    if not dry and (added or revised):
        write_csv(path, header or ["date", "close"], rows)
    return added + revised


def load_csv(path):
    if not path.exists():
        return {}, []
    with open(path) as f:
        rows = list(csv.reader(f))
    header, data = rows[0], rows[1:]
    return header, {r[0]: r[1:] for r in data if r}


def write_csv(path, header, rows):
    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(header)
        for d in sorted(rows):
            w.writerow([d] + rows[d])


XAU_PAIR = ("xau_usd.csv", "xau_usd_ohlc.csv")
# Every file fed by the single shared GC=F fetch — one Yahoo response
# per run keeps closes bit-identical across consumers (OPS-2336) and
# carries volume to the paper_trade overlay + daily VAH benchmark
# (card gold-gc-f-volume-refresh-wire / OPS-2437 follow-up).
GC_F_FILES = XAU_PAIR + ("gc_f_daily_vol.csv", "gc_f_daily_ohlcv.csv")
XAU_RET_LIMIT = 0.15   # gold never legitimately moves >15%/day
                       # (worst real day ~12%, 2026-01-30)

# FX pairs get a FRED secondary source — Yahoo has failed this family
# twice (the 2026-08-28..10-23 every-Friday hole; the stale-since-12-06
# incident). FRED publishes official daily fixings for the same pairs.
# Two uses, both in merge_series after the Yahoo merge:
#  FILL: weekdays missing inside the trailing window get a row at the
#        FRED fixing (flat OHLC for ohlc files; inv_close inverts).
#        Fixing vs Yahoo ~7pm-ET close basis ~0.1-0.3% — see SEAM.md.
#  RECON: file rows vs the fixing, |div| > 1% -> WARN. Fixing-vs-close
#        timing alone produces ~0.3-0.5% on volatile days, so 1% is the
#        noise floor; fires on frozen bad prints too (warn-only —
#        existing rows can't be rewritten).
FRED_FX = {
    "usd_thb.csv": ("DEXTHUS", False),   # THB per USD, file direction
    "usd_eur.csv": ("DEXUSEU", True),    # file stores USD->EUR = 1/x
}
FRED_FX_WINDOW_DAYS = 120
FRED_RECON_TOL = 0.01
_FRED_CACHE = {}


def _fred_fx(sid):
    if sid not in _FRED_CACHE:
        _FRED_CACHE[sid] = fetch_fred(sid)
    return _FRED_CACHE[sid]


# Weekly-hole guard (card xau-fx-weekday-coverage-guard): the
# 2026-08-28..10-23 FX hole dropped every Friday for ~8 weeks while
# Mon-Thu kept appending — invisible to the >GAP_DAYS and >7d-stale
# guards. Learn each series' normal Mon-Fri weekday set from the
# ~WEEK_GUARD_BASE_WEEKS ISO weeks older than the trailing
# WEEK_GUARD_TRAIL_WEEKS, then WARN when an expected weekday is
# absent >=WEEK_GUARD_MIN_ABSENT consecutive of those weeks while
# sibling weekdays are present (a wholly empty week is a gap, owned
# by first_gap_start/the stale guard — not a weekly hole). Only
# Mon-Fri are checked: weekend bars are sporadic session artifacts
# (GC=F emits Sat/Sun bars inconsistently — xau_usd.csv has 1400+,
# the OHLC twin zero). Warn-only: repair stays a human/FRED-backfill
# decision like 2026-12-14.
WEEK_GUARD_TRAIL_WEEKS = 8
WEEK_GUARD_BASE_WEEKS = 26
WEEK_GUARD_BASE_MIN = 4      # need this many baseline weeks to learn from
WEEK_GUARD_MIN_ABSENT = 4    # consecutive absent weeks -> WARN
WEEKDAY_NAMES = ["Mon", "Tue", "Wed", "Thu", "Fri"]


def weekly_hole_check(fname, rows):
    """WARN on stderr when a weekday the series normally trades is
    absent for WEEK_GUARD_MIN_ABSENT+ consecutive of the trailing
    WEEK_GUARD_TRAIL_WEEKS complete ISO weeks."""
    weeks = {}
    for d in rows:
        try:
            dt = date.fromisoformat(d)
        except (TypeError, ValueError):
            continue
        iso = dt.isocalendar()
        weeks.setdefault((iso.year, iso.week), set()).add(dt.weekday())
    cur = date.today().isocalendar()
    ordered = sorted(k for k in weeks if k < (cur.year, cur.week))
    if len(ordered) < WEEK_GUARD_TRAIL_WEEKS + WEEK_GUARD_BASE_MIN:
        return
    trail = ordered[-WEEK_GUARD_TRAIL_WEEKS:]
    baseline = ordered[-(WEEK_GUARD_TRAIL_WEEKS + WEEK_GUARD_BASE_WEEKS)
                     : -WEEK_GUARD_TRAIL_WEEKS]
    need = max(3, -(-3 * len(baseline) // 5))  # ceil(60% of baseline)
    expected = {wd for wd in range(5)
                if sum(wd in weeks[w] for w in baseline) >= need}
    for wd in sorted(expected):
        run = best = 0
        for w in trail:
            present = weeks[w]
            if wd in present or not (present & expected):
                run = 0
            else:
                run += 1
                best = max(best, run)
        if best >= WEEK_GUARD_MIN_ABSENT:
            print(f"  WARN {fname}: weekly hole suspect: "
                  f"{WEEKDAY_NAMES[wd]} absent {best} consecutive "
                  f"weeks of last {len(trail)} — verify source",
                  file=sys.stderr)


def first_gap_start(existing):
    """Earliest date preceding an internal hole > GAP_DAYS, else None."""
    ds = sorted(existing)
    for a, b in zip(ds, ds[1:]):
        da = date.fromisoformat(a)
        db = date.fromisoformat(b)
        if (db - da).days > GAP_DAYS:
            return a
    return None


def _vol_str(b):
    """Volume cell for GC=F aux files — Yahoo returns int contracts,
    occasionally None; store 0 like eval_vah_daily's `or 0` (the
    VOL_FLOOR downstream treats 0/NaN identically)."""
    v = b.get("v")
    return str(int(v)) if v is not None else "0"


def merge_series(fname, dry=False, bars=None):
    symbol, kind, _ = SERIES[fname]
    path = DATA / fname
    header, existing = load_csv(path)
    if kind in ("vol", "ohlcv") and existing:
        # legacy cache rows are tz-stamped ("2000-08-30 04:00:00+00:00",
        # eval_vah_daily's pandas write) — normalize to the date key
        # the fetch produces so dedupe/merge sees one key per day
        existing = {k[:10]: v for k, v in existing.items()}
    last = max(existing) if existing else None

    if bars is None:
        if last is None:
            bars = fetch_bars(symbol, since="2014-01-01")
        else:
            # widen the tail window when stale so multi-week outages
            # self-heal
            stale = (date.today() - date.fromisoformat(last)).days
            days = max(40, stale + 15)
            bars = fetch_bars(symbol, days=days)

    # internal holes: one deep fetch from the earliest gap start covers
    # every later gap too (merge below dedupes by date)
    gap_start = first_gap_start(existing) if existing else None
    if gap_start:
        try:
            deep = fetch_bars(symbol, since=gap_start)
            bars.update({d: b for d, b in deep.items() if d not in bars})
            print(f"  {fname}: gap backfill since {gap_start} "
                  f"(+{len(deep)} bars fetched)")
        except Exception as e:
            print(f"ERROR {fname} gap backfill: {e}", file=sys.stderr)

    if kind == "close":
        want_header = ["date", "close"]
        convert = lambda b: [f"{b['c']:.6f}".rstrip("0").rstrip(".")]
    elif kind == "inv_close":
        want_header = ["date", "close"]
        convert = lambda b: [f"{1.0/b['c']:.8f}".rstrip("0").rstrip(".")]
    elif kind == "ohlcv":
        want_header = ["date", "open", "high", "low", "close", "volume"]
        convert = lambda b: [
            f"{b[k]:.6f}".rstrip("0").rstrip(".") for k in "ohlc"
        ] + [_vol_str(b)]
    elif kind == "vol":
        want_header = ["date", "volume"]
        convert = lambda b: [_vol_str(b)]
    else:  # ohlc
        want_header = ["date", "open", "high", "low", "close"]
        convert = lambda b: [
            f"{b[k]:.6f}".rstrip("0").rstrip(".") for k in "ohlc"]

    header = header or want_header
    rows = dict(existing)
    added = 0
    for d, b in bars.items():
        if d in rows:
            continue            # existing rows are frozen (point-in-time)
        rows[d] = convert(b)
        added += 1

    # Bad-print guards (OPS-2298 warn / OPS-2336 reject):
    #  - GC=F price files (XAU_PAIR + gc_f_daily_ohlcv.csv): a >15%
    #    single-day close move is impossible for gold (worst real day
    #    ~12%, 2026-01-30) -> drop the row. Frozen rows are permanent,
    #    so warn-only is too late for these. The files share ONE GC=F
    #    fetch (see main()), so a one-sided glitch can't diverge them.
    #  - other series: warn-only >15% — VIX/GDX/oil move that much
    #    legitimately, so rejection would lose real data.
    #  - kind "vol" is skipped entirely: contract volume legitimately
    #    swings >15% day to day, so the price-jump test is meaningless.
    if added and kind != "vol":
        # close sits last for close/inv_close/ohlc rows; ohlcv appends
        # volume, so close is second-to-last there
        close_i = -2 if kind == "ohlcv" else -1
        dates = sorted(rows)
        closes = {}
        for d in dates:
            try:
                closes[d] = float(rows[d][close_i])
            except (TypeError, ValueError, IndexError):
                pass
        for d in sorted(x for x in bars if x not in existing):
            i = bisect.bisect_left(dates, d) - 1
            while i >= 0 and dates[i] not in closes:
                i -= 1
            if i < 0 or d not in closes:
                continue
            prev, cur = closes[dates[i]], closes[d]
            if not prev:
                continue
            jump = cur / prev - 1
            if fname in GC_F_FILES and abs(jump) > XAU_RET_LIMIT:
                del rows[d]
                closes.pop(d, None)  # don't let the bad tick poison
                                    # the next day's prev-close check
                added -= 1
                print(f"  REJECT {fname}: {d} close {cur} is "
                      f"{jump * 100:+.1f}% vs {dates[i]} {prev} — "
                      f"impossible for gold, not appended",
                      file=sys.stderr)
            elif abs(jump) > 0.15:
                print(f"  WARN {fname}: {d} close {cur} is "
                      f"{jump * 100:+.1f}% vs {dates[i]} {prev} — "
                      f"suspect tick, verify source",
                      file=sys.stderr)

    # FRED secondary source for FX pairs (see FRED_FX above). Runs
    # after the Yahoo guards so REJECTed dates stay empty for FRED to
    # consider — a rejected Yahoo print does NOT get silently replaced
    # by the fixing (the reject means "don't trust today's source";
    # FRED fill is for ABSENT days, not disputed ones).
    if fname in FRED_FX:
        sid, invert = FRED_FX[fname]
        try:
            fred = _fred_fx(sid)
        except Exception as e:
            fred = {}
            print(f"ERROR {fname} FRED {sid}: {e}", file=sys.stderr)
        if fred:
            cutoff = (date.today()
                      - timedelta(days=FRED_FX_WINDOW_DAYS)).isoformat()
            today_s = date.today().isoformat()
            n_fill = 0
            for fd in sorted(fred):
                if fd < cutoff or fd > today_s or fd in rows:
                    continue
                # pass the RAW fixing — convert() already handles the
                # file's direction (inv_close inverts, ohlc flattens)
                rows[fd] = convert({"o": fred[fd], "h": fred[fd],
                                    "l": fred[fd], "c": fred[fd]})
                n_fill += 1
            if n_fill:
                added += n_fill
                # stderr/WARN: a fill means the primary source missed a
                # tradable day — self-healed but worth a human glance
                print(f"  WARN {fname}: FRED {sid} filled {n_fill} "
                      f"missing day(s) in trailing "
                      f"{FRED_FX_WINDOW_DAYS}d — Yahoo gap, verify",
                      file=sys.stderr)
            # reconciliation: every file row in the window vs fixing
            for d in sorted(x for x in rows
                            if cutoff <= x <= today_s):
                if d not in fred:
                    continue
                try:
                    cur = float(rows[d][-1])
                except (TypeError, ValueError, IndexError):
                    continue
                exp = fred[d] if not invert else 1.0 / fred[d]
                if exp and abs(cur / exp - 1) > FRED_RECON_TOL:
                    print(f"  WARN {fname}: {d} close {cur} diverges "
                          f"{(cur / exp - 1) * 100:+.2f}% from FRED "
                          f"{sid} {exp:.6g} — verify source",
                          file=sys.stderr)

    status = "DRY " if dry else ""
    print(f"{status}{fname}: {symbol} last={last} fetched={len(bars)} "
          f"added={added} total={len(rows)}")
    # stale-series warning: even after merge, a file ending >7 days ago
    # means the source is likely dead. Catches silent stalls the
    # append-only merge can't see (the 2026 FX Friday hole kept
    # appending Mon-Thu rows while every Friday was absent).
    if rows:
        try:
            last_dt = date.fromisoformat(max(rows))
            stale_d = (date.today() - last_dt).days
            if stale_d > 7:
                print(f"  WARN {fname}: file ends {last_dt} "
                      f"({stale_d}d stale) — source may be dead",
                      file=sys.stderr)
        except ValueError:
            pass
    if not dry and added:
        write_csv(path, header, rows)
    weekly_hole_check(fname, rows)
    return added


def _gc_f_shared_bars():
    """One GC=F fetch shared by every GC_F_FILES consumer.

    The files previously fetched GC=F independently — a transient
    glitch in one response could write divergent closes for the same
    date (OPS-2336). Sharing one fetch makes divergence impossible;
    the window covers whichever file is staler. Legacy tz-stamped
    keys (gc_f_daily_ohlcv.csv) normalize to [:10] for the staleness
    math, same as merge_series.
    """
    lasts = []
    for fname in GC_F_FILES:
        _, ex = load_csv(DATA / fname)
        if ex:
            ex = {k[:10]: v for k, v in ex.items()}
        lasts.append(max(ex) if ex else None)
    if any(l is None for l in lasts):
        return fetch_bars("GC=F", since="2014-01-01")
    stale = max((date.today() - date.fromisoformat(l)).days
                for l in lasts)
    return fetch_bars("GC=F", days=max(40, stale + 15))


def main():
    dry = "--dry-run" in sys.argv
    DATA.mkdir(exist_ok=True)
    total = 0
    gc_f_bars = None
    for fname in SERIES:
        try:
            if fname in GC_F_FILES:
                if gc_f_bars is None:
                    gc_f_bars = _gc_f_shared_bars()
                total += merge_series(fname, dry=dry, bars=gc_f_bars)
            else:
                total += merge_series(fname, dry=dry)
        except Exception as e:
            print(f"ERROR {fname}: {e}", file=sys.stderr)
    for fname in FRED_SERIES:
        try:
            total += merge_fred(fname, dry=dry)
        except Exception as e:
            print(f"ERROR {fname}: {e}", file=sys.stderr)
    print(f"{'[dry-run] ' if dry else ''}done: {total} rows added")
    return 0 if total >= 0 else 1


if __name__ == "__main__":
    sys.exit(main())
