#!/usr/bin/env python3
"""Harvest raw GDELT artlist cache files into normalized candidates.

Fetch shards write data/gdelt_raw/<sha1(query|start|end)>.json on
whatever host ran them; --fetch only appends to its --out file after a
unit's whole bisect tree completes, so units cut off by --budget-min
leave cached raw JSON that never reaches cand.jsonl. This script walks
a directory of raw files, assigns each to the plan unit whose
[start,end] window contains its articles' seendates (market tiebreak =
majority sourcecountry: TH->th else us; prefer higher-priority rank),
and emits pool-schema candidate records.

Usage:
  python3 research/gdelt_harvest_raw.py --rawdir data/gdelt_raw \
      --plan data/gdelt_plan.jsonl --out data/gdelt_harvested.jsonl
"""
import argparse
import hashlib
import json
import os
import sys
from collections import Counter
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gdelt_event_backfill as gb  # noqa: E402

GDELT_DT = gb.GDELT_DT


def file_window(arts):
    """(min,max) seendate of articles in a raw file, as datetimes."""
    ds = []
    for a in arts:
        sd = a.get("seendate") or ""
        try:
            ds.append(datetime.strptime(sd, "%Y%m%dT%H%M%SZ"))
        except ValueError:
            pass
    return (min(ds), max(ds)) if ds else (None, None)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rawdir", required=True)
    ap.add_argument("--plan", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    units = [json.loads(l) for l in open(args.plan, encoding="utf-8")
             if l.strip()]
    # unit windows as datetimes
    for u in units:
        u["_s"] = datetime.strptime(u["start"], GDELT_DT)
        u["_e"] = datetime.strptime(u["end"], GDELT_DT)

    out = open(args.out, "w", encoding="utf-8")
    n_files = n_arts = n_recs = n_orphan = 0
    for fn in sorted(os.listdir(args.rawdir)):
        if not fn.endswith(".json"):
            continue
        n_files += 1
        try:
            d = json.load(open(os.path.join(args.rawdir, fn),
                               encoding="utf-8"))
        except Exception as e:
            print(f"!! {fn}: bad json {e}")
            continue
        arts = d.get("articles") or []
        n_arts += len(arts)
        if not arts:
            continue
        lo, hi = file_window(arts)
        # candidate units whose window contains [lo,hi] (with 2d slack —
        # bisect children sit strictly inside the parent window)
        cands = []
        for u in units:
            if lo is None:
                break
            slack_s = u["_s"].timestamp() - 2 * 86400
            slack_e = u["_e"].timestamp() + 2 * 86400
            if lo.timestamp() >= slack_s and hi.timestamp() <= slack_e:
                cands.append(u)
        if not cands:
            n_orphan += 1
            print(f"-- {fn}: no containing unit "
                  f"({lo}..{hi}) — skipped")
            continue
        # tiebreak: market by majority sourcecountry, then lowest rank,
        # then smallest window
        cc = Counter((a.get("sourcecountry") or "") for a in arts)
        mkt_guess = "th" if cc.get("Thailand", 0) >= \
            cc.get("United States", 0) else "us"
        cands.sort(key=lambda u: (
            0 if u["market"] == mkt_guess else 1,
            u.get("_rank", 1),
            (u["_e"] - u["_s"]).days))
        u = cands[0]
        recs = gb.normalize(arts, u)
        for r in recs:
            out.write(json.dumps(r, ensure_ascii=False) + "\n")
        n_recs += len(recs)
        print(f"{fn}: {len(arts)} arts -> {len(recs)} recs "
              f"unit={u['key']} mkt={u['market']} "
              f"ev={u['event_ids'][:2]}")
    out.close()
    print(f"harvest: files={n_files} arts={n_arts} recs={n_recs} "
          f"orphans={n_orphan} -> {args.out}")


if __name__ == "__main__":
    main()
