#!/usr/bin/env python3
"""Import event-corporate-political catalogs -> canonical event store
(card lab-corporate-political-events, OPS-2704).

Catalog jsonl rows are already store-schema shaped; this maps catalog
class -> taxonomy class and appends via store.append (dedupe-keyed,
idempotent). Political yml calendars -> market-level store rows
(entity=SET).

Class map (announcement-anchored variants join the SAME taxonomy
shard as their xdate siblings — ann_date vs effective_date keeps the
PIT anchors distinct per store.py rules):
  rights_issue_ann      -> rights_issue
  dividend_decl_ann     -> dividend_declaration
  product_launch_news   -> product_launch  (merged into product_launch)
  exec_change|product_launch|ma_announcement|buyback -> same
  no_confidence|budget_reading -> same (new shards)

Run: .venv/bin/python import_to_store.py [--dry-run]
"""
import argparse
import json
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent
REPO = ROOT.parents[1]
sys.path.insert(0, str(REPO / "experiments" / "event-store"))
import store  # noqa: E402

CAT = ROOT / "catalog"
TODAY = "2026-12-19"

CLASS_MAP = {"rights_issue_ann": "rights_issue",
             "dividend_decl_ann": "dividend_declaration",
             "product_launch_news": "product_launch"}
POL_CLASSES = ["no_confidence", "budget_reading"]


def corp_records():
    for fp in sorted(CAT.glob("*.jsonl")):
        cls = CLASS_MAP.get(fp.stem, fp.stem)
        if cls in POL_CLASSES:
            continue
        for line in open(fp, encoding="utf-8"):
            r = json.loads(line)
            meta = dict(r.get("meta") or {})
            meta["catalog_file"] = fp.name
            yield {
                "class": cls,
                "subtype": r.get("subtype") or cls,
                "ann_date": r.get("ann_date"),
                "effective_date": None,
                "entity": r.get("entity"),
                "entities": r.get("entities") or [],
                "direction": None,
                "source": r.get("source"),
                "confidence": r.get("confidence") or "medium",
                "card_ref": "OPS-2704",
                "first_seen": TODAY,
                "market": "th",
                "title": r.get("title"),
                "meta": meta,
            }


def pol_records():
    for cls in POL_CLASSES:
        y = yaml.safe_load(open(CAT / f"{cls}.yml"))
        for e in y["events"]:
            yield {
                "class": cls,
                "subtype": cls,
                "ann_date": e["date"],
                "effective_date": None,
                "entity": "SET",
                "entities": ["SET"],
                "direction": None,
                "source": "hand-built calendar (catalog/" + cls + ".yml)",
                "confidence": e.get("confidence") or "medium",
                "card_ref": "OPS-2704",
                "first_seen": TODAY,
                "market": "th",
                "title": e.get("label"),
                "meta": {"note": e.get("note"),
                         "catalog_file": f"{cls}.yml"},
            }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    recs = list(corp_records()) + list(pol_records())
    by_cls = {}
    for r in recs:
        by_cls[r["class"]] = by_cls.get(r["class"], 0) + 1
    print("records to import:", len(recs), by_cls)
    if args.dry_run:
        return
    added = skipped = 0
    for r in recs:
        try:
            _, did = store.append(r)
        except ValueError as e:
            print(f"  ! skip: {e}", file=sys.stderr)
            skipped += 1
            continue
        added += did
        skipped += (not did)
    print(f"appended={added} skipped(existing/bad)={skipped}")


if __name__ == "__main__":
    main()
