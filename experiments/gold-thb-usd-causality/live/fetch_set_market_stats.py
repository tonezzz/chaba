#!/usr/bin/env python3
"""SET/mai monthly+yearly market statistics collector (card
lab-data-expansion-probe, target 3 — SET turnover/value).

Source: SET official static stats files, same no-auth door as
Table_ForeignTrade.xls (see fetch_funds.py setmktstat notes):
  https://www.set.or.th/static/mktstat/Market_Statistics_Month_en_US.xls
      current-year MONTHLY table (Jan..latest month)
  https://www.set.or.th/static/mktstat/Market_Statistics_en_US.xls
      YEARLY table (~last 4 years)
www.set.or.th 301s these to weblink.set.or.th which is NOT behind the
Incapsula wall that guards /api/* — plain GET with a browser UA works.
Files are HTML-table .xls in TIS-620.

Coverage verified 2026-12-19: monthly file = current year monthly;
yearly file = 2022-2025 yearly (rolling window). Contains per market
(SET + mai): index OHLC, TRI, dividend yield, P/E, P/BV, TOTAL TURNOVER
(volume M.Shares + value M.Baht), daily-average turnover, deal counts,
listed-company/security counts, turnover-by-security-type, total
capitalization (par + market value). Excludes debentures/CBs per footnotes.

Daily turnover VALUE (the actual target-3 gap) only exists publicly as
the trailing-5-day /api/set/market/five-day payload — collected forward
by live/fetch_set_market_live.py. This file is the monthly backfill.

Output: data/set_market_stats_monthly.csv
    period,market,section,item,value
  period = 'YYYY-MM' (monthly file) or 'YYYY' (yearly file);
  market = 'SET' or 'mai' (from 'Market Data of SET/mai' block rows);
  section = nearest single-cell header row (e.g. 'SET Index',
  'Total Turnover', 'Turnover by Type of Securities',
  'Total Capitalization'); item = row label verbatim
  ('- Value (M.Baht)', 'SET TRI', ...); value = numeric verbatim
  (units kept in item label).
Upsert by (period, section, item); file stays sorted. Stdlib only.

Usage:
    python3 live/fetch_set_market_stats.py [--data-dir DIR] [--dry-run]
"""
import csv
import re
import sys
import urllib.request
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
OUT_NAME = "set_market_stats_monthly.csv"
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"}

FILES = {
    "month": ("https://www.set.or.th/static/mktstat/"
              "Market_Statistics_Month_en_US.xls", "month"),
    "year": ("https://www.set.or.th/static/mktstat/"
             "Market_Statistics_en_US.xls", "year"),
}

_MONTH_ABBR = {m: i + 1 for i, m in enumerate(
    ["Jan", "Feb", "Mar", "Apr", "May", "Jun",
     "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"])}


class _TableParser(HTMLParser):
    """Collect <tr> rows as lists of <td>/<th> text (stdlib)."""

    def __init__(self):
        super().__init__()
        self.rows = []
        self._row = None
        self._cell = None

    def handle_starttag(self, tag, attrs):
        if tag == "tr":
            self._row = []
        elif tag in ("td", "th") and self._row is not None:
            self._cell = []

    def handle_endtag(self, tag):
        if tag in ("td", "th") and self._cell is not None:
            self._row.append("".join(self._cell).strip())
            self._cell = None
        elif tag == "tr" and self._row is not None:
            self.rows.append(self._row)
            self._row = None

    def handle_data(self, data):
        if self._cell is not None:
            self._cell.append(data)


def _clean(cell):
    c = cell.replace("\xa0", " ").replace("&nbsp;", " ")
    return re.sub(r"\s+", " ", c).strip()


def _num(v):
    v = v.replace(",", "").replace("\xa0", "").strip()
    if v in ("", "-", "–", "n.a.", "N/A"):
        return ""
    try:
        float(v)
        return v
    except ValueError:
        return ""


def fetch(url, timeout=120):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("tis-620", "replace")


def parse_file(doc, freq):
    """-> {(period, market, section, item): value}

    freq 'month': header row carries month abbrevs under a title
    'Monthly Market Statistics YYYY'. freq 'year': header carries years.
    """
    p = _TableParser()
    p.feed(doc)
    rows = [[_clean(c) for c in r] for r in p.rows]

    # title row -> year for monthly file; fall back to '(As of DD/MM/YYYY)'
    title_year = None
    m = re.search(r"Monthly Market Statistics\s+(\d{4})", doc)
    if not m:
        m = re.search(r"As of\s+\d{1,2}/\d{1,2}/(\d{4})", doc)
    if m:
        title_year = int(m.group(1))

    # locate the period header row: a row whose cells are month abbrevs
    # or 4-digit years after the first cell
    periods = None
    header_idx = None
    for i, r in enumerate(rows[:15]):
        cells = [c for c in r if c]
        tail = cells[1:] if len(cells) > 1 else cells
        if freq == "month" and tail and all(
                c.rstrip(".") in _MONTH_ABBR for c in tail):
            if title_year is None:
                raise RuntimeError("month file: could not infer year")
            periods = [f"{title_year}-{_MONTH_ABBR[c.rstrip('.')]:02d}"
                       for c in tail]
            header_idx = i
            break
        if freq == "year" and tail and all(
                re.fullmatch(r"(19|20)\d{2}", c) for c in tail):
            periods = tail
            header_idx = i
            break
    if periods is None:
        raise RuntimeError(f"{freq}: period header row not found")

    out = {}
    section = ""
    market = "SET"
    for r in rows[header_idx + 1:]:
        # drop fully-empty rows
        if not any(r):
            continue
        meaningful = [c for c in r if c]
        # market block markers: 'Market Data of SET' / 'Market Data of mai'
        if meaningful and meaningful[0].lower().startswith(
                "market data of"):
            market = "mai" if "mai" in meaningful[0].lower() else "SET"
            section = ""
            continue
        # single-cell header row (no value tail) -> new section
        if len(meaningful) == 1 and not meaningful[0].startswith("-"):
            tail = r[-len(periods):] if len(r) >= len(periods) else []
            if not any(_num(c) for c in tail):
                section = meaningful[0].rstrip("/").strip()
                continue
        # data row: last len(periods) cells are the period values
        tail = r[-len(periods):] if len(r) >= len(periods) else r
        head = r[:len(r) - len(tail)] if len(r) > len(tail) else []
        item = " ".join(c for c in head if c).strip()
        if not item:
            continue
        vals = [(per, _num(raw)) for per, raw in zip(periods, tail)]
        if not any(v for _, v in vals):
            continue
        # non-dash items are self-describing top-level metrics — they
        # head their own section (covers 'SET TRI', 'Number of Listed
        # Securities', 'Market P/E Ratio' which have '- x' children or
        # stand alone); dash items inherit the current section.
        row_section = section
        if not item.startswith("-"):
            row_section = item
            section = item
        for per, v in vals:
            if v == "":
                continue
            out[(per, market, row_section, item)] = v
    return out


def load_csv(path):
    if not path.exists():
        return {}
    with open(path, newline="") as f:
        return {(r["period"], r["market"], r["section"], r["item"]):
                r["value"] for r in csv.DictReader(f)}


def write_csv(path, rows):
    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["period", "market", "section", "item", "value"])
        for k in sorted(rows):
            w.writerow([k[0], k[1], k[2], k[3], rows[k]])


def main():
    global DATA
    args = sys.argv[1:]
    if "--data-dir" in args:
        DATA = Path(args[args.index("--data-dir") + 1])
    dry = "--dry-run" in args
    only = None
    if "--only" in args:
        only = args[args.index("--only") + 1]

    out_path = DATA / OUT_NAME
    existing = load_csv(out_path)
    fetched = {}
    for tag, (url, freq) in FILES.items():
        if only and tag != only:
            continue
        try:
            doc = fetch(url)
        except Exception as e:
            print(f"ERROR {tag} {url}: {e}", file=sys.stderr)
            continue
        try:
            rows = parse_file(doc, freq)
        except Exception as e:
            print(f"ERROR {tag} parse: {e}", file=sys.stderr)
            continue
        fetched.update(rows)
        print(f"{tag}: {len(rows)} cells "
              f"({min(k[0] for k in rows)}..{max(k[0] for k in rows)})")

    merged = dict(existing)
    added = revised = 0
    for k, v in fetched.items():
        if k not in merged:
            added += 1
        elif merged[k] != v:
            revised += 1
        merged[k] = v
    print(f"{OUT_NAME}: fetched={len(fetched)} added={added} "
          f"revised={revised} total={len(merged)}")
    if not dry and (added or revised):
        write_csv(out_path, merged)
        print(f"wrote {out_path}")
    elif dry:
        print("dry-run: no write")


if __name__ == "__main__":
    main()
