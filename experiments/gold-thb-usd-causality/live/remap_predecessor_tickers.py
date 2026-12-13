#!/usr/bin/env python3
"""Remap predecessor-symbol rows to successor tickers in the SET filing
enumeration manifests.

Card set-fundamentals-pre2023-backfill. SET successor lineages found via
/api/set/company/delisted-company + news-feed gap analysis (2026-12-13):

  BANPUU -> BANPU   old BANPU PCL merged into new BANPU 2026-07-31
  TRUEE  -> TRUE    old True Corp merged (True-Dtac) 2023-03-01
  GULFI  -> GULF    Gulf Energy Dev + Intuch merger -> GULF 2025-04-01
  NTL    -> TIDLOR  NTL voluntarily delisted, TIDLOR Holdings
                    registered as replacement 2025-05-15 (SET notice)

Excluded deliberately: BPP (BANPU Power, separate listed co), DTAC
(merged into new True but never traded as TRUE), INTUCH (merged into
GULF but not a panel universe member).

Rewrites ticker -> successor and stamps prev_symbol=<old> on rows in:
  data/set50_factsheets/filing_urls_pre2023.jsonl
  data/set50_factsheets/news_index_pre2023.jsonl
  data/set50_factsheets/one_report_urls.jsonl
Idempotent: rows already carrying prev_symbol are skipped.

Usage (on tony-dell, from experiments/gold-thb-usd-causality/):
  python3 live/remap_predecessor_tickers.py [--dry-run]
"""
import json
import os
import sys

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
DATA = os.path.join(ROOT, "data", "set50_factsheets")

MAP = {"BANPUU": "BANPU", "TRUEE": "TRUE", "GULFI": "GULF", "NTL": "TIDLOR"}
FILES = ("filing_urls_pre2023.jsonl", "news_index_pre2023.jsonl",
         "one_report_urls.jsonl")


def remap(path, dry):
    rows = []
    changed = 0
    with open(path) as f:
        for line in f:
            try:
                r = json.loads(line)
            except Exception:
                rows.append(line)
                continue
            t = r.get("ticker")
            if t in MAP and "prev_symbol" not in r:
                r["prev_symbol"] = t
                r["ticker"] = MAP[t]
                changed += 1
                line = json.dumps(r, ensure_ascii=False) + "\n"
            rows.append(line)
    if changed and not dry:
        tmp = path + ".tmp"
        with open(tmp, "w") as f:
            f.writelines(rows)
        os.replace(tmp, path)
    return changed


def main():
    dry = "--dry-run" in sys.argv
    for name in FILES:
        p = os.path.join(DATA, name)
        if not os.path.exists(p):
            print("%s: missing, skipped" % name)
            continue
        n = remap(p, dry)
        print("%s: %d rows %s" % (name, n, "would remap" if dry else "remapped"))


if __name__ == "__main__":
    main()
