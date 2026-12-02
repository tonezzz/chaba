#!/usr/bin/env python3
"""Build a fresh out-of-sample brief+spec set for gemini-decision-1 noul.

No API calls. Two phases:

  python3 g4-decision-gate-fnfresh-build.py --audit
      Emit a deterministic 50-card review pool (brief+spec) from the same
      kanban snapshot the spec60 builder used, disjoint by card ID AND
      normalized brief from every prior Decisions set, including spec60.

  python3 g4-decision-gate-fnfresh-build.py
      Read results/g4-decision-gate-fnfresh-hand-audit.json (labels, kinds,
      reasons written by hand from brief+spec alone) and emit the final
      dataset, review file, and one batched Decisions payload. The prompt
      string is copied verbatim from g4-decision-gate-spec60-payload.json;
      only the card inputs change.

Selection is deterministic and random-seed independent: eligible cards are
sorted by ID, then sampled with a fixed stride len(candidates)//50 starting
at index 0. The hand audit chooses 40 from that fixed pool.
"""
import argparse
import json
import re
from pathlib import Path

import yaml

RESULTS = Path(__file__).resolve().parent / "results"
BASE = Path("/tmp/opencode/cards-baseline/docs/ssot/kanban/cards")
PRIORS = [
    RESULTS / "g4-decision-gate-expanded-dataset.json",
    Path("/tmp/opencode/decision-gate-heldout-dataset.json"),
    RESULTS / "g4-decision-gate-heldout110-dataset.json",
    RESULTS / "g4-decision-gate-validation130-dataset.json",
    RESULTS / "g4-decision-gate-diverse60-dataset.json",
    RESULTS / "g4-decision-gate-spec60-dataset.json",
]
POOL_N = 50
FINAL_N = 40

NEG = [
    "details in the note", "nothing needed", "no action needed", "no further action",
    "test fixture", "blocked on approval", "awaiting approval", "approval required",
    "decision needed before", "human-owned step", "only after", "not yet",
    "waiting in the backlog", "parked", "deferred", "on hold", "not needed",
    "no-op", "informational", "for orientation", "tracker card", "umbrella card",
    "monitor only", "nothing to do", "needs tony", "ask tony", "needs kk",
    "maintenance window", "credentials required", "blocked_by",
]
ACTION = re.compile(
    r"\b(verify|build|make|authorize|ground|update|fix|add|investigate|reconcile|"
    r"audit|check|evaluate|deploy|redeploy|publish|document|record|review|compare|"
    r"create|remove|restore|migrate|configure|enable|disable|implement|close|"
    r"clarify|measure|probe|run|test|confirm|resolve|trim|align|upgrade|switch|"
    r"re-run|rerun|schedule|extend|coordinate|lock in|rebuild|route|stop|preserve|"
    r"benchmark|re-keyword|give|harden|write|finish|complete|prune|report|sweep|"
    r"keep|drop|seal|wire|land|sync|mend|rekey|replace|retire|split|fold|map)\b")


def norm(s):
    return re.sub(r"\W+", " ", s.lower()).strip()


blocked_ids, blocked_briefs = set(), set()
used_priors = []
for p in PRIORS:
    if not p.exists():
        continue
    used_priors.append(str(p))
    for it in json.load(open(p))["items"]:
        blocked_ids.add(it["id"])
        blocked_briefs.add(norm(it["brief"]))

cards = {}
for folder in (BASE, BASE / "archive"):
    for f in sorted(folder.glob("*.yml")):
        cards.setdefault(f.stem, (f, "active" if folder == BASE else "archive"))

candidates = []
for cid, (f, source) in sorted(cards.items()):
    if cid in blocked_ids:
        continue
    try:
        d = yaml.safe_load(open(f)) or {}
    except yaml.YAMLError:
        continue
    brief = str(d.get("brief") or "").replace("\n", " ").strip()
    spec = str(d.get("spec") or "").replace("\n", " ").strip()
    if not (100 <= len(brief) <= 600 and 300 <= len(spec) <= 2600):
        continue
    if norm(brief) in blocked_briefs:
        continue
    candidates.append({"id": cid, "brief": brief, "spec": spec, "source": source})

step = max(1, len(candidates) // POOL_N)
pool = candidates[::step][:POOL_N]
for i, c in enumerate(pool, 1):
    text = (c["brief"] + " " + c["spec"]).lower()
    c["n"] = i
    c["suggest_label"] = not any(m in text for m in NEG) and bool(ACTION.search(c["brief"]))

ap = argparse.ArgumentParser(description=__doc__)
ap.add_argument("--audit", action="store_true", help="emit the review pool only")
args = ap.parse_args()

if args.audit:
    review = "\n\n".join(
        f"[{c['n']}] {c['id']} ({c['source']}) SUGGEST={'READY' if c['suggest_label'] else 'NOT_READY'}\n"
        f"BRIEF: {c['brief']}\nSPEC: {c['spec'][:900]}"
        for c in pool
    )
    (RESULTS / "g4-decision-gate-fnfresh-review-pool.txt").write_text(review + "\n")
    json.dump({"schema": "decision-gate-fnfresh-pool", "snapshot": str(BASE),
               "priors": used_priors, "eligible": len(candidates), "stride": step,
               "pool": pool},
              open(RESULTS / "g4-decision-gate-fnfresh-pool.json", "w"), indent=2)
    print("snapshot", len(cards), "blocked_ids", len(blocked_ids),
          "eligible", len(candidates), "stride", step, "pool", len(pool),
          "suggest_ready", sum(1 for c in pool if c["suggest_label"]))
    raise SystemExit(0)

audit = json.load(open(RESULTS / "g4-decision-gate-fnfresh-hand-audit.json"))
by_id = {c["id"]: c for c in pool}
items = []
for entry in audit:
    c = by_id[entry["id"]]
    assert entry["label"] in (True, False) and entry["reason"].strip()
    items.append({
        "n": len(items) + 1, "id": c["id"], "brief": c["brief"], "spec": c["spec"],
        "source": c["source"], "label": entry["label"], "kind": entry["kind"],
        "label_reason": entry["reason"],
    })
assert len(items) == FINAL_N, f"expected {FINAL_N} hand-audited cards, got {len(items)}"
assert len({i["id"] for i in items}) == FINAL_N
assert not ({i["id"] for i in items} & blocked_ids), "overlap with a prior set"
pos = sum(1 for i in items if i["label"])
assert pos >= 15, f"need >=15 positives, got {pos}"

q = json.load(open(RESULTS / "g4-decision-gate-spec60-payload.json"))["questions"]["ready_1"]
# spec60 numbered each question ("Is card N ready ...?"). Copy its template
# verbatim except for that card number; using the ready_1 text unchanged for
# every card produced one constant answer for the whole batch.
template = q["instructions"]
assert "card 1 ready" in template
questions = {}
for i in items:
    qq = dict(q)
    qq["instructions"] = template.replace("card 1 ready", f"card {i['n']} ready", 1)
    questions[f"ready_{i['n']}"] = qq
text = "Kanban cards with their briefs and specs:\n" + "\n\n".join(
    f"Card {i['n']} [{i['id']}]\nBRIEF: {i['brief']}\nSPEC: {i['spec']}" for i in items)
payload = {"model": "gemini-decision-1", "input": text, "questions": questions}

review = "\n\n".join(
    f"[{i['n']}] {i['id']} ({i['source']}) LABEL={'READY' if i['label'] else 'NOT_READY'} kind={i['kind']}\n"
    f"REASON: {i['label_reason']}\nBRIEF: {i['brief']}\nSPEC: {i['spec']}"
    for i in items)
(RESULTS / "g4-decision-gate-fnfresh-review.txt").write_text(review + "\n")

ds = {
    "schema": "decision-gate-fnfresh-dataset",
    "date": "2026-11-30",
    "source": "Fresh deterministic-stride sample from /tmp/opencode/cards-baseline kanban snapshot; disjoint by id and normalized brief from expanded, heldout110, validation130, diverse60, spec60 and /tmp heldout",
    "label_rule": "Hand audited from brief+spec alone. READY = concrete action/deliverable and target with no external gate; NOT_READY = approval/decision gate, blocked dependency, credentials/maintenance window, umbrella/audit-only scope, or descriptive/done-only text.",
    "selection": f"sorted by card id, fixed stride {step} over {len(candidates)} eligible cards, first {POOL_N} sampled; 40 hand-selected from that fixed pool",
    "counts": {"ready": pos, "not_ready": FINAL_N - pos},
    "families": {},
    "items": items,
}
for i in items:
    if not i["label"]:
        ds["families"][i["kind"]] = ds["families"].get(i["kind"], 0) + 1
json.dump(ds, open(RESULTS / "g4-decision-gate-fnfresh-dataset.json", "w"), indent=2)
json.dump(payload, open(RESULTS / "g4-decision-gate-fnfresh-payload.json", "w"), indent=2)
spec_q = json.load(open(RESULTS / "g4-decision-gate-spec60-payload.json"))["questions"]
template_ok = all(
    questions[f"ready_{n}"]["instructions"] ==
    spec_q["ready_1"]["instructions"].replace("card 1 ready", f"card {n} ready", 1)
    and questions[f"ready_{n}"]["type"] == spec_q["ready_1"]["type"]
    for n in range(1, FINAL_N + 1))
print("dataset", len(items), "ready", pos, "not_ready", FINAL_N - pos,
      "families", ds["families"], "prompt template identical:", template_ok)
