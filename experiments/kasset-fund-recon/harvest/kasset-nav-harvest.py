#!/usr/bin/env python3
"""kasset-nav-harvest — daily NAV series for held KAsset funds.

KAsset fund profile pages embed the FULL daily NAV history as JSON
(DataPerNavTable_DIV / DataPerNavGraph_DIV) — same scrape as
experiments/gold-thb-usd-causality/live/fetch_funds.py (proven
2026-12-09). No auth, no K-My Funds API needed.

Fetches the 4 funds recon tracks (2 held + 2 watchlist) and upserts
per-fund CSVs:

  date,nav,offer,bid,nav_total_thb

  nav          daily NAV (mark price)
  offer        selling price — units = amount / offer on subscriptions
  bid          redemption price — units = amount / bid on redemptions
  nav_total_thb  fund AUM, verbatim (may carry thousands separators)

Writes : $BANK_HARVEST_DIR/kasset-nav/<FUND>.csv  (default
         ~/bank-harvest/kasset-nav/) — idempotent upsert by date;
         existing rows are frozen (point-in-time), new dates append,
         file stays date-sorted. Same convention as fetch_funds.py.

         --data-dir DIR redirects output (e.g. the committed bootstrap
         snapshot under inputs/kasset-nav/).

kasset-recon.py consumes these when present (live dir first, then the
committed inputs/ snapshot); absent -> statement-NAV estimates as
before.

Usage:
  python3 harvest/kasset-nav-harvest.py [--data-dir DIR] [--dry-run]
                                        [--funds K-FIXED-A,...]
"""
import csv
import json
import os
import sys
import time
import urllib.request
from pathlib import Path

HERE = Path(os.environ.get(
    "BANK_HARVEST_DIR", Path.home() / "bank-harvest"))
OUT_DIR = HERE / "kasset-nav"

# era-B funds tracked by kasset-recon (X_FUND / DESC_FUND): 2 held +
# 2 watchlist. Page slug == fund code.
FUNDS = ["K-TREASURY", "K-WPBALANCED", "K-FIXED-A", "K-FIXEDPRO"]

UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) chaba-kasset-nav"}
PAGE = ("https://www.kasikornasset.com/kasset/en/mutual-fund/"
        "fund-template/Pages/%s.aspx")
HEADER = ["date", "nav", "offer", "bid", "nav_total_thb"]


def http(url, timeout=120):
    req = urllib.request.Request(url, headers=UA)
    return urllib.request.urlopen(req, timeout=timeout).read()


def extract_json_array(html, marker):
    """First JSON array literal after `marker` — brace-matched, string-
    and escape-aware (the page embeds several arrays)."""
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
    return "" if v is None else str(v)


def fetch_nav(fund):
    """{date: [nav, offer, bid, nav_total_thb]} — full published history."""
    html = http(PAGE % fund, timeout=180).decode("utf-8", "replace")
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


def load_csv(path):
    if not path.exists():
        return {}, []
    with open(path) as f:
        rows = list(csv.reader(f))
    return rows[0], {r[0]: r[1:] for r in rows[1:] if r}


def merge_file(path, new_rows, dry=False):
    """Upsert {date: fields} into path; existing dates are frozen."""
    header, existing = load_csv(path)
    header = header or HEADER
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
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(header)
            for d in sorted(rows):
                w.writerow([d] + rows[d])
    return added


def main():
    global OUT_DIR
    args = sys.argv[1:]
    if "--data-dir" in args:
        OUT_DIR = Path(args[args.index("--data-dir") + 1])
    dry = "--dry-run" in args
    funds = FUNDS
    if "--funds" in args:
        funds = [f.strip().upper() for f in
                 args[args.index("--funds") + 1].split(",") if f.strip()]

    rc = 0
    for fund in funds:
        try:
            rows = fetch_nav(fund)
            merge_file(OUT_DIR / f"{fund}.csv", rows, dry=dry)
        except Exception as e:
            print(f"ERROR {fund}: {e}", file=sys.stderr)
            rc = 1
        time.sleep(0.5)   # be polite — pages are 0.6-7MB each
    return rc


if __name__ == "__main__":
    sys.exit(main())
