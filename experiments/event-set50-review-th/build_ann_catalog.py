#!/usr/bin/env python3
"""Build SET50 review ANNOUNCEMENT-date catalog (v2) — closes the
pre-runup leg left open in RESULTS.md.

Inputs:
  - data/set_index_reviews/rosters.jsonl  (published = SET announcement)
  - catalog/events.jsonl                  (v1 effective-date groups)
Output: catalog/events_ann.jsonl
  {id, date=published, period, eff_date, groups:{added,dropped,...}}

Only ORIGINAL roster files count — revised/updated/methodology-change
PDFs (_revise, _revised, _Update, _v2, _PSH, _Merger, -Update-) are
excluded; their `published` is a post-hoc fix, not the announcement.
Pre-2015 XLS rows have published=null -> skipped (announcement leg is
2015-01 -> 2026-07). Guards: published must fall 1-60 days BEFORE
period_start (announcement window ~2wk); a period with no non-revised
candidate falls back to a revised file inside the window (H1-2017
exists only as _v2, pub 2016-12-16 = the real announcement).
"""
import json, os, re
from datetime import date

ROOT = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.expanduser(
    "~/CascadeProjects/chaba-data/gold-thb-usd-causality/data")
if not os.path.isdir(os.path.join(DATA, "set_pit_stocks")):
    DATA = os.path.expanduser(
        "~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/data")
ROSTERS = os.path.join(DATA, "set_index_reviews", "rosters.jsonl")
V1 = os.path.join(ROOT, "catalog", "events.jsonl")
OUT = os.path.join(ROOT, "catalog", "events_ann.jsonl")

# filenames that are post-hoc revisions, not the review announcement
REV = re.compile(r"revise|revised|_update|-update-|_v2|_psh|-merger",
                 re.I)


def main():
    # period -> published date. Pass 1: non-revised files inside the
    # 1-60d pre-period announcement window. Pass 2: revised files only
    # for periods pass 1 missed (e.g. H1-2017 exists only as _v2).
    cand = {}
    for line in open(ROSTERS):
        r = json.loads(line)
        if r.get("index") != "SET50" or not r.get("published"):
            continue
        per = r["period_start"]
        try:
            gap = (date.fromisoformat(per)
                   - date.fromisoformat(r["published"])).days
        except ValueError:
            continue
        if not (1 <= gap <= 60):
            continue
        rev = bool(REV.search(r.get("file", "")))
        cand.setdefault(per, []).append((rev, r["published"]))
    pub = {}
    for per, lst in cand.items():
        orig = [p for rev, p in lst if not rev]
        pick = max(orig) if orig else max(p for _, p in lst)
        pub[per] = pick

    v1 = {json.loads(l)["period"]: json.loads(l)
          for l in open(V1) if l.strip()}
    rows = []
    for per, pdate in sorted(pub.items()):
        e = v1.get(per)
        if not e:
            continue
        rows.append({
            "id": "REVA-" + per,
            "date": pdate,
            "type": "set50_review_ann",
            "period": per,
            "eff_date": e["date"],
            "groups": e["groups"],
        })
    with open(OUT, "w") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    print(f"wrote {len(rows)} announcement events -> {OUT}")
    for r in rows:
        print(" ", r["id"], "ann:", r["date"], "eff:", r["eff_date"])


if __name__ == "__main__":
    main()
