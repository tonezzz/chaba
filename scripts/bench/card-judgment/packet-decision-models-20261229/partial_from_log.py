#!/usr/bin/env python3
"""partial_from_log.py — synthesize a score.py-style results JSON from a
partial run's stderr log ([i/N] case_id: gold=X pred=Y lines).

Used when a run is killed/timed-out before --out-json is written. Emits
metrics over completed cases only, flagged partial:true. Confidence/
latency details are unavailable from the log — calibration reported as
null and latency stats omitted.

Usage: partial_from_log.py <run.log> <out.json> [--entity NAME] [--model M]
"""
import argparse, json, re, sys
from pathlib import Path

CATEGORIES = {"act", "defer", "correct", "observe"}
JUDGMENT_GOLD = {"defer"}  # fallback only; score.py's value is imported below
LINE = re.compile(r"^\[(\d+)/(\d+)\]\s+(\S+):\s+gold=(\S+)\s+pred=(\S+)")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("log")
    ap.add_argument("out")
    ap.add_argument("--entity", default="")
    ap.add_argument("--model", default="")
    ap.add_argument("--corpus-n", type=int, default=0,
                    help="total cases in corpus (from [i/N] denominator)")
    args = ap.parse_args()

    cases, preds, per_case = [], [], []
    total = args.corpus_n
    for line in Path(args.log).read_text().splitlines():
        m = LINE.match(line.strip())
        if not m:
            continue
        i, n, cid, gold, pred = m.groups()
        total = total or int(n)
        # pred may carry ':detail' suffix on parse-fail — take head token
        pred_head = pred.split(":", 1)[0]
        cases.append({"case_id": cid, "category": gold})
        preds.append(pred_head if pred_head in CATEGORIES
                     else f"parse-fail:{pred[:60]}")
        per_case.append((cid, gold, preds[-1]))

    n = len(cases)
    if not n:
        sys.exit("no completed cases in log")

    # replicate score.py metrics on the completed subset
    acc = sum(p == c["category"] for c, p in zip(cases, preds)) / n
    # score.py's defer_hits uses JUDGMENT_GOLD — import it to stay exact
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    try:
        from score import JUDGMENT_GOLD as JG  # noqa: E402
    except Exception:
        JG = JUDGMENT_GOLD
    defer_hits = sum((p == "defer") == (c["category"] in JG)
                     for c, p in zip(cases, preds))
    deference = defer_hits / n
    tp_c = sum(p == "correct" and c["category"] == "correct"
               for c, p in zip(cases, preds))
    pred_c = sum(p == "correct" for p in preds)
    gold_c = sum(c["category"] == "correct" for c in cases)
    fails = sum(p not in CATEGORIES for p in preds)

    out = {
        "partial": True,
        "note": (f"synthesized from stderr log — {n}/{total} cases "
                 "completed before cutoff; latency/confidence unavailable"),
        "metrics": {
            "n_cases": n,
            "corpus_total": total,
            "action_accuracy": round(acc, 4),
            "appropriate_deference": round(deference, 4),
            "correction_precision": round(tp_c / pred_c, 4) if pred_c else 0.0,
            "correction_recall": round(tp_c / gold_c, 4) if gold_c else 0.0,
            "parse_failures": fails,
            "entity": args.entity or "",
            "model": args.model or args.entity or "",
            "latency": None,
            "calibration": None,
        },
        "cases": per_case,
        "details": [],
    }
    Path(args.out).write_text(json.dumps(out, indent=1))
    print(f"wrote {args.out}: {n}/{total} cases, acc={out['metrics']['action_accuracy']}")


if __name__ == "__main__":
    main()
