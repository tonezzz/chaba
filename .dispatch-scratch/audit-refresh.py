#!/usr/bin/env python3
import json, sys, importlib.util
from pathlib import Path
spec = importlib.util.spec_from_file_location(
    "la", str(Path("scripts/lessons-audit.py").resolve()))
la = importlib.util.module_from_spec(spec); spec.loader.exec_module(la)
lessons = json.load(open(".dispatch-scratch/lessons-snapshot.json"))
rows = [la.audit_one(l["slug"], l.get("topic",""), l.get("level",""),
                     l.get("next_review",""), l.get("content","") or "")
        for l in lessons]
prows = la.polish_rows(rows)
print(f"total={len(rows)} polish_flagged={len(prows)} sig={la.flag_signature(prows)}")
counts = {}
for r in rows:
    for f in r["flags"]: counts[f] = counts.get(f,0)+1
print(json.dumps(counts, indent=1, sort_keys=True))
for r in prows:
    print(r["slug"], "|", r["topic"], "|", r["level"], "| nr:", r["next_review"],
          "|", ",".join(f for f in r["flags"] if f.startswith(("R1:","R3:","R4:"))))
json.dump(rows, open(".dispatch-scratch/audit-rows.json","w"), indent=1)
