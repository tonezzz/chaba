#!/usr/bin/env python3
"""Post-pass verification: fresh op:list content=1 -> audit_one flags,
plus per-lesson body/meta checks for the 15 touched lessons."""
import importlib.util
import json
import re
import sys
import urllib.request

spec = importlib.util.spec_from_file_location(
    "la", "scripts/lessons-audit.py")
la = importlib.util.module_from_spec(spec)
spec.loader.exec_module(la)

req = urllib.request.Request(
    la.API, data=json.dumps({"op": "list", "content": 1}).encode(),
    headers={"Content-Type": "application/json"})
d = json.loads(urllib.request.urlopen(req, timeout=120).read().decode())
lessons = d.get("lessons", [])
print("total lessons:", len(lessons))

rows = [la.audit_one(l["slug"], l.get("topic", ""), l.get("level", ""),
                     l.get("next_review", ""), l.get("content") or "")
        for l in lessons]
polish = [r for r in rows
          if any(f.startswith(("R1:", "R3:", "R4:")) for f in r["flags"])]
print("polish-flagged:", len(polish))
for r in polish:
    print(" ", r["slug"], r["topic"][:50], r["flags"])

by_slug = {l["slug"]: l for l in lessons}
TOUCHED = ["lesson-049482bc8bc7", "lesson-06ecd4245705",
           "lesson-0c5b4a35ae59", "lesson-163c276cd838",
           "lesson-38e0e5554998", "lesson-3da75cff08b2",
           "lesson-4cd98cb67e49", "lesson-857690e2fb8c",
           "lesson-a07842afb644", "lesson-a13d6913fa2f",
           "lesson-b1d67e8abe4d", "lesson-c9aec5da771d",
           "lesson-d0a458bfcf0b", "lesson-d130c4fe95c8",
           "lesson-f3529160993a"]
orig = json.load(open("/tmp/flagged-lessons.json"))
print("\n--- per-lesson checks ---")
for s in TOUCHED:
    l = by_slug.get(s)
    if not l:
        print(f"{s}: MISSING from list!")
        continue
    m = l.get("meta") or {}
    c = l.get("content") or ""
    o = orig.get(s, {})
    oc = o.get("content") or ""
    notes = []
    if l.get("wiki_title") != o.get("wiki_title"):
        notes.append(f"wiki_title {o.get('wiki_title')!r} -> {l.get('wiki_title')!r}")
    if m.get("next_review") != o.get("meta", {}).get("next_review"):
        notes.append(f"nr {o.get('meta', {}).get('next_review')} -> {m.get('next_review')}")
    if m.get("level") != o.get("meta", {}).get("level"):
        notes.append(f"level {o.get('meta', {}).get('level')} -> {m.get('level')}")
    if m.get("learned_at") != o.get("meta", {}).get("learned_at"):
        notes.append(f"learned_at {o.get('meta', {}).get('learned_at')} -> {m.get('learned_at')}")
    if s == "lesson-d0a458bfcf0b":
        en = c.split("=== ไทย ===")[0]
        notes.append("SSOT ptr in EN: " + str("SSOT runbook:" in en))
    if s == "lesson-d130c4fe95c8":
        notes.append("pointer: " + str("adobe-stock-model-options" in c))
        notes.append("thai: " + str(bool(re.search(r"[\u0e00-\u0e7f]", c))))
    if s == "lesson-0c5b4a35ae59":
        notes.append("level now: " + str(m.get("level")))
        notes.append("no_th meta: " + str(m.get("no_th")))
    # body drift check: for byte-identical re-files, content should equal orig
    if s not in ("lesson-d0a458bfcf0b", "lesson-d130c4fe95c8"):
        same = (c == oc)
        notes.append("body_identical=" + str(same))
        if not same:
            # find first diff
            for i, (a, b) in enumerate(zip(c, oc)):
                if a != b:
                    notes.append(f"first_diff@{i}: {oc[max(0,i-30):i+30]!r} -> {c[max(0,i-30):i+30]!r}")
                    break
            notes.append(f"len {len(oc)} -> {len(c)}")
    print(f"{s}: " + "; ".join(notes))

# stale pages must be gone from lesson rows
for stale in ("Education:HF-Image-Model-Research-2026-11-27",
              "Education:NCM-code-block-composer-exploration"):
    hits = [l["slug"] for l in lessons if l.get("wiki_title") == stale]
    print(f"stale {stale}: rows={hits}")

json.dump(rows, open("/tmp/audit-after.json", "w"), indent=1,
          ensure_ascii=False)
counts = {}
for r in rows:
    for f in r["flags"]:
        counts[f] = counts.get(f, 0) + 1
print("\nflag_counts:", json.dumps(counts, indent=1))

# emit the lesson-polish-after report in the audit-report shape
from datetime import datetime, timezone
flagged_rows = [r for r in rows if r["flags"]]
report = {"generated": datetime.now(timezone.utc).isoformat(),
          "total": len(rows), "flagged": len(flagged_rows),
          "flag_counts": counts, "get_errors": 0,
          "flagged_rows": flagged_rows,
          "polish": {"pass": "2026-11-28", "card": "lesson-polish-run",
                     "polish_flagged_before": 15,
                     "polish_flagged_after": len(polish)}}
out = sys.argv[1] if len(sys.argv) > 1 else \
    "docs/reports/lesson-audit/lesson-polish-after-2026-11-28.json"
with open(out, "w") as f:
    json.dump(report, f, indent=1, ensure_ascii=False)
print("wrote", out)
