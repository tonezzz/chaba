#!/usr/bin/env python3
"""Grade the fresh out-of-sample FN arm at fixed threshold 0.5 only.

No API calls, no secrets, no threshold sweeps, no gate adoption. Reports the
false-negative rate and its Wilson 95% interval over the hand-audited READY
cards, alongside the full confusion matrix.
"""
import json
import math
from pathlib import Path

RESULTS = Path(__file__).resolve().parent / "results"
THRESHOLD = 0.5
ds = json.load(open(RESULTS / "g4-decision-gate-fnfresh-dataset.json"))
resp = json.load(open(RESULTS / "g4-decision-gate-fnfresh-response.json"))
answers = resp["answers"]
assert len(ds["items"]) == len(answers) == 40

rows = []
for it in ds["items"]:
    a = answers[f"ready_{it['n']}"]
    rows.append({
        "n": it["n"], "id": it["id"], "label": it["label"], "kind": it["kind"],
        "label_reason": it["label_reason"], "p_yes": a["noul"],
        "confidence": a.get("confidence"),
    })

labels = [r["label"] for r in rows]
pred = [r["p_yes"] >= THRESHOLD for r in rows]
tp = sum(1 for p, l in zip(pred, labels) if l and p)
fn = sum(1 for p, l in zip(pred, labels) if l and not p)
tn = sum(1 for p, l in zip(pred, labels) if not l and not p)
fp = sum(1 for p, l in zip(pred, labels) if not l and p)
pos_n, neg_n = sum(labels), len(labels) - sum(labels)


def wilson(k, n, z=1.96):
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return {"low": round(max(0, c - h), 4), "high": round(min(1, c + h), 4)}


confusion = {
    "tp": tp, "fn": fn, "tn": tn, "fp": fp, "n": len(labels),
    "accuracy": round((tp + tn) / len(labels), 4),
    "approve_precision": round(tp / (tp + fp), 4) if tp + fp else None,
    "approve_recall": round(tp / pos_n, 4),
    "false_negative_rate": round(fn / pos_n, 4),
    "false_approval_rate": round(fp / neg_n, 4),
}
out = {
    "schema": "decision-gate-fnfresh-graded",
    "date": "2026-11-30",
    "source": "One batched gemini-decision-1 noul call over 40 fresh brief+spec cards, disjoint from all prior Decisions sets; hand-audited labels; fixed threshold only",
    "threshold": THRESHOLD,
    "counts": {"ready": pos_n, "not_ready": neg_n},
    "families": ds["families"],
    "usage": resp.get("usage"),
    "confusion": confusion,
    "false_negative_rate_wilson95": wilson(fn, pos_n),
    "false_approval_rate_wilson95": wilson(fp, neg_n),
    "false_rejects_at_0.5": [r["id"] for r in rows if r["label"] and not r["p_yes"] >= THRESHOLD],
    "false_approvals_at_0.5": [r["id"] for r in rows if not r["label"] and r["p_yes"] >= THRESHOLD],
    "attempt_note": "A first batched call used the ready_1 instruction text for every card, so the API returned one constant answer; it is preserved as g4-decision-gate-fnfresh-response.invalid-card-number.json and is excluded from grading. The numbers here come from one corrected call with spec60's per-card numbering template.",
    "research_only": "No threshold tuning, no gate adoption; human dispatch approval and ada_preflight preconditions remain authoritative. No wiki publish.",
    "rows": rows,
}
json.dump(out, open(RESULTS / "g4-decision-gate-fnfresh-graded.json", "w"), indent=2)
print("confusion", confusion)
print("fn_wilson95", out["false_negative_rate_wilson95"])
print("fp_wilson95", out["false_approval_rate_wilson95"])
print("false_rejects", out["false_rejects_at_0.5"])
print("false_approvals", out["false_approvals_at_0.5"])
