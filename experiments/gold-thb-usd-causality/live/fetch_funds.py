#!/usr/bin/env python3
"""Thai asset data collector for the gold/THB/USD causality lab.

Config-driven via live/thai-assets.json — extend the series list there,
not in this file. Stdlib only (no pandas/yfinance).

Sources:
  kasset     KAsset mutual-fund pages embed full daily NAV history as
             JSON (DataPerNavTable_DIV / DataPerNavGraph_DIV); BE-year
             dates -> ISO. Mutual funds have no exchange volume;
             nav_total_thb is the AUM proxy (kept verbatim, may carry
             thousands separators).
  yahoo      Yahoo chart API daily bars (chunked period1/2 — very long
             ranges downsample to monthly). TDEX.BK = ThaiDEX SET50 ETF.
             Yahoo ^SET.BK/^SET50.BK index feeds are BROKEN (1 row) —
             use the siamchart source for indices.
  siamchart  SET index EOD zips, free + no auth:
               set-archive_EOD_LAST.zip          latest trading day only
               set-archive_EOD.zip               current-year archive
               set-archive_EOD_1970-LAST.zip    full history (bootstrap)
             Per-day CSVs carry <TICKER>,<DTYYYYMMDD>,O,H,L,C,<VOL> for
             every SET security AND index. Verified 2026-12-09 against
             set.or.th quotes: SET close 1467.57 / volume 9960856214
             identical. VOL = SET's index "volume" field (share volume;
             set.or.th labels the column '000 Shares but the raw value
             is ~1e10 — stored verbatim, do not rescale).
  setmktstat SET official static stats files (set.or.th/static/mktstat/,
             served as HTML-table .xls in TIS-620, no auth — NOT behind
             the Incapsula wall that guards /api/*):
               Table_ForeignTrade.xls  foreign investor monthly
             BUY/SELL value, SET + mai columns, Jan-1995 -> present,
             Million Baht verbatim (monthly granularity; the file is
             refreshed ~monthly).

Output: experiments/gold-thb-usd-causality/data/<file> — idempotent
upsert by date; existing rows are frozen (point-in-time), missing dates
are appended, file stays date-sorted. Same convention as collect.py.

Usage:
    python3 live/fetch_funds.py [--config live/thai-assets.json]
                                [--data-dir DIR] [--dry-run]
"""
import csv
import io
import json
import re
import sys
import time
import urllib.parse
import urllib.request
import zipfile
from datetime import date, datetime, timezone
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent      # gold-thb-usd-causality/
DATA = ROOT / "data"
DEFAULT_CONFIG = Path(__file__).resolve().parent / "thai-assets.json"
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) chaba-lab-collector"}

SIAM_BASE = "https://siamchart.com/downloads/"
SIAM_LAST = SIAM_BASE + "set-archive_EOD_LAST.zip"        # latest day, ~40KB
SIAM_YEAR = SIAM_BASE + "set-archive_EOD.zip"             # this year, ~8MB
SIAM_FULL = SIAM_BASE + "set-archive_EOD_1970-LAST.zip"   # all history, ~102MB
BOOTSTRAP_SINCE = "2000-01-01"   # deep-history floor for missing files
STALE_DAYS = 10                  # newest stored date this far behind -> refetch

HEADERS = {
    "kasset": ["date", "nav", "offer", "bid", "nav_total_thb"],
    "yahoo": ["date", "open", "high", "low", "close", "adj_close", "volume"],
    "siamchart": ["date", "open", "high", "low", "close", "volume"],
    "setmktstat": ["date", "set_buy_mbath", "set_sell_mbath",
                   "mai_buy_mbath", "mai_sell_mbath"],
}


def http(url, timeout=60):
    req = urllib.request.Request(url, headers=UA)
    return urllib.request.urlopen(req, timeout=timeout).read()


# ---------- generic CSV upsert (same convention as collect.py) ----------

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


def merge_file(path, source, new_rows, dry=False):
    """Upsert {date: [fields]} into path; existing dates are frozen."""
    header, existing = load_csv(path)
    header = header or HEADERS[source]
    added = 0
    rows = dict(existing)
    for d, fields in new_rows.items():
        if d not in rows:
            rows[d] = fields
            added += 1
    last = max(rows) if rows else None
    status = "DRY " if dry else ""
    print(f"{status}{path.name}: fetched={len(new_rows)} added={added} "
          f"total={len(rows)} last={last}")
    if not dry and added:
        write_csv(path, header, rows)
    return added


def first_gap_start(existing):
    """Earliest date preceding an internal hole >10 days, else None."""
    ds = sorted(existing)
    for a, b in zip(ds, ds[1:]):
        if (date.fromisoformat(b) - date.fromisoformat(a)).days > 10:
            return a
    return None


# ---------- kasset: mutual-fund NAV from embedded page JSON ----------

def extract_json_array(html, marker):
    start = html.find('[{"date"', html.find(marker))
    if start < 0:
        raise RuntimeError("array not found after " + marker)
    depth = 0
    instr = False
    esc = False
    for i in range(start, len(html)):
        c = html[i]
        if esc:
            esc = False
            continue
        if c == "\\":
            esc = True
            continue
        if c == '"':
            instr = not instr
            continue
        if instr:
            continue
        if c == "[":
            depth += 1
        elif c == "]":
            depth -= 1
            if depth == 0:
                return html[start:i + 1]
    raise RuntimeError("unbalanced array")


def be_to_iso(s):
    # "04/12/2569" -> 2026-12-04 (Buddhist era year)
    d, m, y = s.split("/")
    return "%04d-%02d-%02d" % (int(y) - 543, int(m), int(d))


def _cell(v):
    if v is None:
        return ""
    return str(v)


def fetch_kasset_nav(fund):
    """Return {date: [nav, offer, bid, nav_total_thb]} — full history."""
    url = ("https://www.kasikornasset.com/kasset/en/mutual-fund/"
           "fund-template/Pages/%s.aspx" % fund)
    html = http(url, timeout=120).decode("utf-8", "replace")
    if "DataPerNavTable_DIV" in html:
        marker = "DataPerNavTable_DIV"
    elif "DataPerNavGraph_DIV" in html:
        marker = "DataPerNavGraph_DIV"
    else:
        raise RuntimeError("no NAV array for " + fund)
    rows = json.loads(extract_json_array(html, marker))
    out = {}
    for r in rows:
        df = r.get("dateFormat")
        if not df or r.get("nav") in (None, ""):
            continue
        out[be_to_iso(df)] = [
            _cell(r["nav"]), _cell(r.get("selling_price")),
            _cell(r.get("redemption_price")), _cell(r.get("nav_total")),
        ]
    return out


# ---------- yahoo: daily OHLCV (chunked; downsample-safe) ----------

def _yahoo_chunk(symbol, p1, p2):
    url = ("https://query1.finance.yahoo.com/v8/finance/chart/"
           + urllib.parse.quote(symbol) + "?interval=1d"
           + f"&period1={p1}&period2={p2}&events=div%2Csplit")
    d = json.loads(http(url, timeout=60))
    res = (d.get("chart") or {}).get("result") or []
    if not res:
        return {}
    r = res[0]
    ts = r.get("timestamp") or []
    q = r["indicators"]["quote"][0]
    adj = (r["indicators"].get("adjclose") or [{}])[0].get("adjclose")
    out = {}
    for i, tt in enumerate(ts):
        c = q["close"][i]
        if c is None:
            continue
        day = datetime.fromtimestamp(tt, timezone.utc).date().isoformat()
        out[day] = [
            _cell(q["open"][i]), _cell(q["high"][i]), _cell(q["low"][i]),
            _cell(c), _cell(adj[i] if adj else c), _cell(q["volume"][i]),
        ]
    return out


def fetch_yahoo_bars(symbol, since=None, days=None):
    """{date: [o,h,l,c,adj_close,volume]}.

    since='YYYY-MM-DD' -> chunked full history from that date.
    days=N -> single recent window.
    """
    now = int(time.time())
    if days is not None:
        p1 = int((datetime.now(timezone.utc).timestamp()) - days * 86400)
        return _yahoo_chunk(symbol, p1, now + 86400)
    p1 = int(datetime.fromisoformat(since).replace(
        tzinfo=timezone.utc).timestamp())
    out = {}
    t = p1
    while t < now:
        t2 = min(t + 2 * 365 * 86400, now)
        try:
            out.update(_yahoo_chunk(symbol, t, t2))
        except Exception as e:
            print(f"  yahoo {symbol} chunk err {e}", file=sys.stderr)
        t = t2
        time.sleep(0.3)
    return out


def merge_yahoo(path, symbol, dry=False):
    header, existing = load_csv(path)
    if not existing:
        bars = fetch_yahoo_bars(symbol, since="2001-01-01")
    else:
        stale = (date.today() - date.fromisoformat(max(existing))).days
        bars = fetch_yahoo_bars(symbol, days=max(60, stale + 15))
        gap = first_gap_start(existing)
        if gap:
            try:
                deep = fetch_yahoo_bars(symbol, since=gap)
                for d, b in deep.items():
                    bars.setdefault(d, b)
                print(f"  {path.name}: gap backfill since {gap} "
                      f"(+{len(deep)} bars)")
            except Exception as e:
                print(f"  {path.name} gap backfill err {e}", file=sys.stderr)
    return merge_file(path, "yahoo", bars, dry=dry)


# ---------- siamchart: SET index EOD zips ----------

def _zip_index_rows(blob, wanted, since=None):
    """Parse one EOD zip -> {ticker: {date: [o,h,l,c,vol]}} for wanted.

    since='YYYY-MM-DD' skips members by filename date without
    decompressing them (names are set-history_EOD_YYYY-MM-DD.csv).
    """
    out = {t: {} for t in wanted}
    date_re = re.compile(r"(\d{4}-\d{2}-\d{2})")
    bad = []
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        for name in z.namelist():
            if not name.endswith(".csv"):
                continue
            if since:
                m = date_re.search(name)
                # unparseable names are kept (row dates are authoritative)
                if m and m.group(1) < since:
                    continue
            # parse into a temp map — a member that fails mid-stream is
            # dropped whole rather than leaving a partial day behind
            day_rows = {t: {} for t in wanted}
            try:
                with z.open(name) as fh:
                    text = io.TextIOWrapper(fh, encoding="utf-8",
                                            errors="replace")
                    for line in text:
                        parts = line.rstrip("\n").split(",")
                        if len(parts) < 7 or parts[0] not in wanted:
                            continue
                        d = "%s-%s-%s" % (parts[1][0:4], parts[1][4:6],
                                          parts[1][6:8])
                        day_rows[parts[0]][d] = [
                            _cell(parts[2]), _cell(parts[3]),
                            _cell(parts[4]), _cell(parts[5]),
                            _cell(parts[6]),
                        ]
            except Exception as e:
                # e.g. set-history_EOD_2018-09-14.csv has a bad deflate
                # block upstream — skip the day, keep the rest
                bad.append((name.split("/")[-1], str(e)))
                continue
            for t in wanted:
                out[t].update(day_rows[t])
    if bad:
        print(f"  siamchart: skipped {len(bad)} unreadable zip members: "
              f"{bad[:10]}", file=sys.stderr)
    return out


def _fetch_zip(url, wanted, timeout=300, since=None):
    return _zip_index_rows(http(url, timeout=timeout), wanted, since=since)


def merge_siamchart(siam, dry=False):
    """siam: {ticker: filename}. Upserts each index CSV under DATA."""
    tickers = sorted(siam)
    latest_rows = _fetch_zip(SIAM_LAST, tickers)   # {ticker: {date: row}}

    all_dates = [d for rows in latest_rows.values() for d in rows]
    latest_day = max(all_dates) if all_dates else None
    print(f"siamchart latest day: {latest_day}")

    fetched = {t: dict(rows) for t, rows in latest_rows.items()}
    this_year = date.today().year

    # classify each ticker once; big zips are fetched once per run, not
    # per ticker (the full archive is ~102MB)
    missing, need_year, need_full_since = [], [], {}
    for ticker in tickers:
        header, existing = load_csv(DATA / siam[ticker])
        last = max(existing) if existing else None
        if not existing:
            missing.append(ticker)
            continue
        if not (last and latest_day):
            continue
        stale = (date.fromisoformat(latest_day) -
                 date.fromisoformat(last)).days
        if stale <= STALE_DAYS:
            continue
        if date.fromisoformat(last).year >= this_year:
            need_year.append(ticker)          # gap inside this year
        else:
            need_full_since[ticker] = last    # gap crosses year boundary

    if missing or need_full_since:
        since = (BOOTSTRAP_SINCE if missing else
                 min(need_full_since.values()))
        who = missing + sorted(need_full_since)
        print(f"  siamchart: deep fetch for {who} (since {since})")
        rows = _fetch_zip(SIAM_FULL, who, timeout=600, since=since)
        for t in who:
            fetched.setdefault(t, {}).update(rows.get(t, {}))
        # full archive ends at last year-end — top up current YTD for
        # everyone who needed deep history plus the in-year gap-fillers
        year_who = who + need_year
        rows = _fetch_zip(SIAM_YEAR, year_who)
        for t in year_who:
            fetched.setdefault(t, {}).update(rows.get(t, {}))
    elif need_year:
        print(f"  siamchart: year-archive gap fill for {need_year}")
        rows = _fetch_zip(SIAM_YEAR, need_year)
        for t in need_year:
            fetched.setdefault(t, {}).update(rows.get(t, {}))

    for ticker in tickers:
        merge_file(DATA / siam[ticker], "siamchart",
                   fetched.get(ticker, {}), dry=dry)


# ---------- setmktstat: SET static stats files (foreign trading) ----------

SETMKTSTAT_FOREIGN = ("https://www.set.or.th/static/mktstat/"
                      "Table_ForeignTrade.xls")

_MONTHS = {m: i + 1 for i, m in enumerate(
    ["Jan", "Feb", "Mar", "Apr", "May", "Jun",
     "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"])}


class _TableParser(HTMLParser):
    """Collect <tr> rows as lists of <td> text (stdlib, no deps)."""

    def __init__(self):
        super().__init__()
        self.rows = []
        self._row = None
        self._cell = None

    def handle_starttag(self, tag, attrs):
        if tag == "tr":
            self._row = []
        elif tag == "td" and self._row is not None:
            self._cell = []

    def handle_endtag(self, tag):
        if tag == "td" and self._cell is not None:
            self._row.append("".join(self._cell).strip())
            self._cell = None
        elif tag == "tr" and self._row is not None:
            self.rows.append(self._row)
            self._row = None

    def handle_data(self, data):
        if self._cell is not None:
            self._cell.append(data)


def _mon_year(s):
    # "Nov-2026" -> "2026-11-01" (first-of-month ISO, sortable)
    m = re.match(r"^\s*([A-Za-z]{3})-(\d{4})\s*$", s)
    if not m or m.group(1).capitalize() not in _MONTHS:
        return None
    return "%s-%02d-01" % (m.group(2), _MONTHS[m.group(1).capitalize()])


def _num(v):
    v = v.replace("\xa0", "").replace(",", "").replace(" ", "").strip()
    return "" if v in ("", "-") else v


def fetch_setmktstat_foreign():
    """{date: [set_buy, set_sell, mai_buy, mai_sell]} — M.Baht verbatim.

    SET's official 'Foreign Trading' monthly file: foreign investor
    buy/sell value for SET and mai, Jan-1995 -> present. Full history
    every fetch; merge_file upserts by month.
    """
    doc = http(SETMKTSTAT_FOREIGN, timeout=120).decode("tis-620", "replace")
    p = _TableParser()
    p.feed(doc)
    out = {}
    for row in p.rows:
        if len(row) < 5:
            continue
        d = _mon_year(row[0])
        if d:
            out[d] = [_num(row[i]) for i in range(1, 5)]
    return out


# ---------- driver ----------

def report_holdings(cfg):
    """Value Tony's fund units at each series' latest NAV. Units come
    from the last consolidated statement (as_of in the config) and only
    change on a buy/redeem; NAVs refresh daily."""
    total = 0.0
    for h in cfg.get("holdings") or []:
        try:
            _, data = load_csv(DATA / h["file"])
            last = max(data)
            nav = float(data[last][0])
            val = float(h["units"]) * nav
            total += val
            print(f"holding {h['fund']}: {float(h['units']):,.4f} units "
                  f"x {nav:.4f} ({last}) = {val:,.2f} THB "
                  f"[units as of {h.get('as_of', '?')}]")
        except Exception as e:
            print(f"ERROR holding {h.get('fund')}: {e}", file=sys.stderr)
    if total:
        print(f"holdings total: {total:,.2f} THB")


def main():
    global DATA
    args = sys.argv[1:]
    cfg_path = Path(args[args.index("--config") + 1]) \
        if "--config" in args else DEFAULT_CONFIG
    if "--data-dir" in args:
        DATA = Path(args[args.index("--data-dir") + 1])
    dry = "--dry-run" in args

    cfg = json.loads(cfg_path.read_text())
    series = cfg["series"]

    # group siamchart series so each zip is fetched once per run
    siam = {s["ticker"]: s["file"]
            for s in series if s["source"] == "siamchart"}

    for s in series:
        if s["source"] == "siamchart":
            continue
        try:
            if s["source"] == "kasset":
                rows = fetch_kasset_nav(s["fund"])
                merge_file(DATA / s["file"], "kasset", rows, dry=dry)
            elif s["source"] == "yahoo":
                merge_yahoo(DATA / s["file"], s["symbol"], dry=dry)
            elif s["source"] == "setmktstat":
                merge_file(DATA / s["file"], "setmktstat",
                           fetch_setmktstat_foreign(), dry=dry)
        except Exception as e:
            print(f"ERROR {s['file']}: {e}", file=sys.stderr)

    if siam:
        try:
            merge_siamchart(siam, dry=dry)
        except Exception as e:
            print(f"ERROR siamchart: {e}", file=sys.stderr)

    report_holdings(cfg)


if __name__ == "__main__":
    main()
