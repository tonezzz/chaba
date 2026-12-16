#!/usr/bin/env python3
"""Post-pass verification for lesson-polish-run 2026-12-16.

Fetches op:list content=1 fresh, applies audit_one, writes the
lesson-polish-after JSON + prints before/after flag comparison.
"""
import json
import sys
import urllib.request
from datetime import date
from pathlib import Path

API = "https://idc03.taila0626a.ts.net:10000/lesson"
TODAY = date.today().isoformat()
OUT = Path("docs/reports/lesson-audit")

sys.path.insert(0, "scripts")
import importlib.util
spec = importlib.util.spec_from_file_location("la", "scripts/lessons-audit.py")
la = importlib.util.module_from_spec(spec)
spec.loader.exec_module(la)


def main():
    req = urllib.request.Request(
        API, data=json.dumps({"op": "list", "content": 1}).encode(),
        headers={"Content-Type": "application/json"})
    d = json.loads(urllib.request.urlopen(req, timeout=180).read().decode())
    lessons = d.get("lessons", [])
    print(f"fetched {len(lessons)} lessons (source={d.get('source')})")

    rows = [la.audit_one(l["slug"], l.get("topic", ""), l.get("level", ""),
                          l.get("next_review", ""), l.get("content") or "")
            for l in lessons]
    flagged = [r for r in rows if r["flags"]]
    prows = la.polish_rows(rows)
    counts = {}
    for r in flagged:
        for f in r["flags"]:
            counts[f] = counts.get(f, 0) + 1

    report = {"generated": la.datetime.now(la.timezone.utc).isoformat(),
              "total": len(rows), "flagged": len(flagged),
              "flag_counts": counts,
              "polish_flagged": len(prows),
              "polish_signature": la.flag_signature(prows),
              "flagged_rows": flagged,
              "polish_rows": prows}
    dated = OUT / f"lesson-polish-after-{TODAY}.json"
    OUT.mkdir(parents=True, exist_ok=True)
    dated.write_text(json.dumps(report, indent=1, ensure_ascii=False))
    print(f"after: {len(rows)} lessons, {len(flagged)} flagged rows, "
          f"{len(prows)} R1/R3/R4, sig={report['polish_signature']!r}")
    print(json.dumps(counts, indent=1, sort_keys=True))
    for r in prows:
        print("  STILL-FLAGGED:", r["slug"], r["topic"], r["flags"])
    print(f"-> {dated}")


if __name__ == "__main__":
    main()
