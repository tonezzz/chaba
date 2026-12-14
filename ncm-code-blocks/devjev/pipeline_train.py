#!/usr/bin/env python3
"""Pipeline-next-step unit v0: grouped CV over the silver workflow corpus.

Spec: pipeline-task-spec.md. Pre-registered gates in
preregistration-pipeline-run1.md before this script's first run.
Vocabulary is rebuilt per fold from TRAIN repos only; task text is rebuilt
from the mapped vocabulary so no fold sees test-derived block names.
No secrets. No spend.
"""
import hashlib
import json
import sys
from collections import Counter
from pathlib import Path

import numpy as np
import torch
import torch.nn as nn

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

import p1_train as t1  # noqa: E402

SALT = "devjev-pipeline-cv-20261214"
NFOLD = 5
K = 16
FAMILIES = ("checkout", "setup", "install", "test", "build", "artifact", "other")


def fold_of(repo: str) -> int:
    return int(hashlib.sha256((repo + SALT).encode()).hexdigest()[:2], 16) % NFOLD


def family(block: str) -> str:
    if block == "actions/checkout":
        return "checkout"
    if block.startswith("actions/setup-"):
        return "setup"
    if block.endswith("upload-artifact") or block.endswith("download-artifact"):
        return "artifact"
    if block == "run-install-deps":
        return "install"
    if block == "run-test":
        return "test"
    if block == "run-build":
        return "build"
    return "other"


def fam_counts(prefix):
    c = Counter(family(b) for b in prefix)
    return {f: c.get(f, 0) for f in FAMILIES}


def rebuild(facts: str, prefix, remaining: int) -> str:
    fc = fam_counts(prefix)
    return (f"{facts}. So far: " + ", ".join(f"{f} {fc[f]}" for f in FAMILIES) +
            f". Assembled before: {' > '.join(prefix) if prefix else 'nothing'}. "
            f"Remaining steps: {remaining}. Choose the next step block.")


def main():
    out = ROOT / "pipeline-v1"
    out.mkdir(exist_ok=True)
    recs = [json.loads(l) for l in
            (ROOT / "pipeline-corpus.jsonl").read_text().splitlines()]
    for r in recs:
        r["facts"] = r["task"].split(". So far:")[0]
        r["fold"] = fold_of(r["repo"])
    corpus_sha = hashlib.sha256(
        (ROOT / "pipeline-corpus.jsonl").read_bytes()).hexdigest()
    decl = {"schema": "devjev-pipeline-v1-folds/v0", "salt": SALT, "nfolds": NFOLD,
            "corpus_sha256": corpus_sha,
            "folds": {str(f): sorted({r["repo"] for r in recs if r["fold"] == f})
                      for f in range(NFOLD)}}
    (out / "split-declaration.json").write_text(
        json.dumps(decl, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    n = len(recs)
    pred = np.zeros(n, dtype=int)
    control_pred = np.zeros(n, dtype=int)
    gold_m = np.zeros(n, dtype=int)
    vocab_per_fold = {}
    majority_hits = []
    for f in range(NFOLD):
        te = np.where([r["fold"] == f for r in recs])[0]
        it = np.where([r["fold"] != f for r in recs])[0]
        cnt = Counter()
        for i in it:
            cnt.update([recs[i]["gold_block"]] + recs[i]["prefix"])
        top = [b for b, _ in sorted(cnt.items(), key=lambda kv: (-kv[1], kv[0]))[:K]]
        vocab = top + ["other"]
        vi = {b: i for i, b in enumerate(vocab)}
        vocab_per_fold[str(f)] = vocab
        mp = lambda b: b if b in vi else "other"  # noqa: E731
        texts = [rebuild(r["facts"], [mp(b) for b in r["prefix"]], r["remaining"])
                 for r in recs]
        X = np.stack([t1.featurize(t) for t in texts])
        y = np.array([vi[mp(r["gold_block"])] for r in recs])
        gold_m[te] = y[te]
        bm = t1.BlockHead(len(vocab))
        t1.train_head(bm, X[it], y[it], nn.CrossEntropyLoss(), 42)
        pred[te] = t1.predict_blocks(bm, X[te]).argmax(axis=1)
        maj = Counter(y[it].tolist()).most_common(1)[0][0]
        majority_hits.append(float((y[te] == maj).mean()))
        rng = np.random.default_rng(42 + f)
        y_shuf = y.copy()
        y_shuf[it] = rng.permutation(y[it])
        cm = t1.BlockHead(len(vocab))
        t1.train_head(cm, X[it], y_shuf[it], nn.CrossEntropyLoss(), 42)
        control_pred[te] = t1.predict_blocks(cm, X[te]).argmax(axis=1)

    ok = pred == gold_m
    per_fold = []
    for f in range(NFOLD):
        te = np.where([r["fold"] == f for r in recs])[0]
        per_fold.append({"fold": f, "n": int(len(te)),
                         "repos": len(decl["folds"][str(f)]),
                         "accuracy": round(float(ok[te].mean()), 4),
                         "majority": round(majority_hits[f], 4),
                         "control": round(float((control_pred[te] == gold_m[te]).mean()), 4)})
    accs = [p["accuracy"] for p in per_fold]
    majority = float(np.mean(majority_hits))
    control = float((control_pred == gold_m).mean())
    chance = round(1 / max(2, len(set(gold_m.tolist()))), 4)
    nd = {"distinct_predicted_blocks": int(len(set(pred.tolist()))),
          "distinct_gold_blocks": int(len(set(gold_m.tolist())))}
    nd["pass"] = bool(nd["distinct_predicted_blocks"] >= 2 and nd["distinct_gold_blocks"] >= 2)
    gates = {
        "accuracy": float(ok.mean()) >= 0.50,
        "shuffled_control": control <= max(chance, majority) + 0.05,
        "nondegeneracy": nd["pass"],
        "provenance_complete": all(r.get("repo") and r.get("license") and
                                   r.get("content_sha256") for r in recs),
        "no_promotion": True,
    }
    summary = {"n": n, "repos": len({r["repo"] for r in recs}),
               "block_choice_accuracy": round(float(ok.mean()), 4),
               "mean_fold": round(float(np.mean(accs)), 4),
               "std_fold": round(float(np.std(accs)), 4),
               "majority_baseline": round(majority, 4),
               "shuffled_control_accuracy": round(control, 4),
               "chance": chance}
    results = {"schema": "devjev-pipeline-v1-results/v0",
               "unit": {"id": "devjev-pipeline-next-step", "version": "v0"},
               "code_revision": hashlib.sha256(
                   (Path(__file__).read_bytes() + (ROOT / "p1_train.py").read_bytes())
               ).hexdigest(),
               "corpus_sha256": corpus_sha, "salt": SALT, "k": K,
               "summary": summary, "per_fold": per_fold, "gates": gates,
               "nondegeneracy": nd,
               "verdict": "watch" if all(gates.values()) else "stop"}
    (out / "results.json").write_text(
        json.dumps(results, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    preds = [{"id": r["id"], "repo": r["repo"], "fold": r["fold"],
              "gold_block": vocab_per_fold[str(r["fold"])][int(gold_m[i])],
              "pred_block": vocab_per_fold[str(r["fold"])][int(pred[i])],
              "control_block": vocab_per_fold[str(r["fold"])][int(control_pred[i])]}
             for i, r in enumerate(recs)]
    (out / "predictions.json").write_text(
        json.dumps(preds, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    (out / "vocab.json").write_text(
        json.dumps(vocab_per_fold, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"summary": summary, "per_fold": per_fold, "gates": gates,
                      "nondegeneracy": nd, "verdict": results["verdict"]},
                     indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
