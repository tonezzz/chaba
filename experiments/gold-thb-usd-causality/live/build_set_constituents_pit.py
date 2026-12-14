#!/usr/bin/env python3
"""Build data/set_constituents_pit.csv from parsed review rosters.

Input : data/set_index_reviews/rosters.jsonl  (live/parse_set_index_reviews.py)
Output: data/set_constituents_pit.csv

Schema (one row per index-member per roster interval):
    index,symbol,valid_from,valid_to,source_file,published

Interval rules
--------------
SET reviews are semi-annual (period = Jan-Jun / Jul-Dec) and a period
can be covered by several documents:

* documents published BEFORE the period start are pre-period
  revisions — only the latest one defines the roster for the whole
  period (e.g. H1-2016-Merger.pdf pub 2015-12-30 supersedes the
  2015-12-14 original).
* documents published INSIDE the period ("revised"/"update" files,
  e.g. HEMRAJ-out 2015-04-29, GLOW-out 2019-05-28) split it: the
  previous roster holds until the day before publication, the new
  roster holds from the publication date. Publication date is used as
  the change boundary — conservative (never earlier than SET made the
  list public).
* XLS-era documents carry no parsed publish date -> treated as
  pre-period, i.e. effective for the full period.

Source-year typo guard: SET50_100_H1_2025_revise.pdf says
"Update on April 2, 2024" for the Jan-Jun 2025 period — the year is a
typo; dates >90 days before period start get re-based to the period's
year when the result lands inside the period.

valid_to of the last interval in a period runs to the day before the
next period's first boundary (periods are contiguous; the H1-2024
period starts Jan 2 because Jan 1 was a holiday).

Symbol aliases: the 2005-2010 XLS files variously label TRUE
Corporation as ticker "1" or "TRUE" (they never co-occur in one
roster). Normalized to "TRUE" — the symbol used by the lab's price
files. Other era tickers ('M', 'U', 'S', 'CP7-11', 'TT&T', ...) are
kept verbatim; they are real symbols, not parse artifacts.

Run from experiments/gold-thb-usd-causality/:
  python3 live/build_set_constituents_pit.py [--rosters FILE] [--out FILE]
"""
import csv
import json
import sys
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ROSTERS = ROOT / "data" / "set_index_reviews" / "rosters.jsonl"
OUT = ROOT / "data" / "set_constituents_pit.csv"

# era ticker aliases -> canonical lab symbol
ALIASES = {"1": "TRUE"}


def d(s):
    return date.fromisoformat(s) if s else None


def fix_pub_year(pub, pstart, pend):
    """Correct the H1-2025 'Update on April 2, 2024' typo."""
    if not pub or not pstart:
        return pub, False
    p = d(pub)
    if p < pstart - timedelta(days=90):
        try:
            cand = p.replace(year=pstart.year)
        except ValueError:
            return pub, False
        if pstart - timedelta(days=45) <= cand <= pend + timedelta(days=45):
            return cand.isoformat(), True
    return pub, False


def intervals_for_group(recs):
    """recs: roster records for one (index, period). Returns
    [(valid_from, valid_to, symbols, file, published), ...]."""
    pstart = d(recs[0]["period_start"])
    pend = d(recs[0]["period_end"])
    docs = []
    for r in recs:
        pub, fixed = fix_pub_year(r.get("published"), pstart, pend)
        docs.append({"pub": d(pub) or pstart - timedelta(days=1),
                     "file": r["file"], "symbols": r["symbols"],
                     "published": pub, "year_fixed": fixed})
    docs.sort(key=lambda x: x["pub"])
    pre = [x for x in docs if x["pub"] < pstart]
    inside = [x for x in docs if pstart <= x["pub"] <= pend]
    # latest pre-period doc is the base roster; if none, the earliest
    # doc covers the whole period from its publication
    if pre:
        base = pre[-1]
        first_from = pstart
    else:
        base = docs[0]
        first_from = max(base["pub"], pstart)
    out = []
    cur_from, cur = first_from, base
    for doc in inside:
        if doc["pub"] <= cur_from:
            # same-day or earlier revision: latest wins outright
            cur = doc
            continue
        out.append((cur_from, doc["pub"] - timedelta(days=1),
                    cur["symbols"], cur["file"], cur["published"]))
        cur_from, cur = doc["pub"], doc
    out.append((cur_from, pend, cur["symbols"], cur["file"],
                cur["published"]))
    return out


def main():
    args = sys.argv[1:]
    rosters = Path(args[args.index("--rosters") + 1]) \
        if "--rosters" in args else ROSTERS
    out = Path(args[args.index("--out") + 1]) if "--out" in args else OUT
    recs = [json.loads(l) for l in rosters.open()]
    groups = defaultdict(list)
    for r in recs:
        groups[(r["index"], r["period_start"], r["period_end"])].append(r)

    # per index: ordered intervals, then stitch valid_to across periods
    per_index = defaultdict(list)
    for (idx, ps, pe), rs in groups.items():
        for iv in intervals_for_group(rs):
            per_index[idx].append((iv[0], iv[1], iv[2], iv[3], iv[4]))

    rows = []
    for idx in sorted(per_index):
        ivs = sorted(per_index[idx], key=lambda x: x[0])
        for i, (vf, vt, syms, f, pub) in enumerate(ivs):
            # valid_to runs to the day before the next boundary
            nxt = ivs[i + 1][0] if i + 1 < len(ivs) else None
            end = (nxt - timedelta(days=1)) if nxt else vt
            for s in syms:
                rows.append({"index": idx, "symbol": ALIASES.get(s, s),
                             "valid_from": vf.isoformat(),
                             "valid_to": end.isoformat(),
                             "source_file": f,
                             "published": pub or ""})
    rows.sort(key=lambda r: (r["index"], r["valid_from"], r["symbol"]))
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", newline="") as fo:
        w = csv.DictWriter(fo, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    n_int = sum(len(v) for v in per_index.values())
    print(f"{len(rows)} rows -> {out}  ({n_int} intervals)")
    for idx in sorted(per_index):
        ivs = per_index[idx]
        print(f"  {idx}: {len(ivs)} intervals, "
              f"{ivs[0][0]}..{ivs[-1][1]}")


if __name__ == "__main__":
    main()
