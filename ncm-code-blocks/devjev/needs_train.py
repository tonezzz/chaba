#!/usr/bin/env python3
"""Needs-graph unit v0: grouped CV over the silver workflow corpus.

Task per example: does job A depend on job B (binary, `needs` vs `no-need`)?
Pre-registered in preregistration-needs-run1.md before first run. Splits by
repo; primary metric AUC on the pooled out-of-fold probabilities.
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

SALT = "devjev-needs-cv-20261214"
NFOLD = 5
LABELS = ("no-need", "needs")


def fold_of(repo: str) -> int:
    return int(hashlib.sha256((repo + SALT).encode()).hexdigest()[:2], 16) % NFOLD


def auc(prob, y):
    # average ranks for ties: a plain argsort rank biases AUC when probs tie
    order = np.argsort(prob, kind="mergesort")
    xs = prob[order]
    ranks = np.empty(len(prob), dtype=float)
    i = 0
    while i < len(xs):
        j = i
        while j + 1 < len(xs) and xs[j + 1] == xs[i]:
            j += 1
        ranks[order[i:j + 1]] = (i + j) / 2.0 + 1.0
        i = j + 1
    pos = y == 1
    n_pos, n_neg = int(pos.sum()), int((~pos).sum())
    if n_pos == 0 or n_neg == 0:
        return float("nan")
    return float((ranks[pos].sum() - n_pos * (n_pos + 1) / 2) / (n_pos * n_neg))


def main():
    out = ROOT / "needs-v1"
    out.mkdir(exist_ok=True)
    recs = [json.loads(l) for l in
            (ROOT / "needs-corpus.jsonl").read_text().splitlines()]
    for r in recs:
        r["fold"] = fold_of(r["repo"])
    corpus_sha = hashlib.sha256((ROOT / "needs-corpus.jsonl").read_bytes()).hexdigest()
    X = np.stack([t1.featurize(r["task"]) for r in recs])
    y = np.array([1 if r["gold_block"] == "needs" else 0 for r in recs])
    fold = np.array([r["fold"] for r in recs])

    decl = {"schema": "devjev-needs-v1-folds/v0", "salt": SALT, "nfolds": NFOLD,
            "corpus_sha256": corpus_sha,
            "folds": {str(f): sorted({r["repo"] for r in recs if r["fold"] == f})
                      for f in range(NFOLD)}}
    (out / "split-declaration.json").write_text(
        json.dumps(decl, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    n = len(recs)
    prob = np.zeros(n)
    control_prob = np.zeros(n)
    for f in range(NFOLD):
        te = np.where(fold == f)[0]
        it = np.where(fold != f)[0]
        bm = t1.BlockHead(2)
        t1.train_head(bm, X[it], y[it], nn.CrossEntropyLoss(), 42)
        with torch.no_grad():
            prob[te] = torch.softmax(bm(torch.tensor(X[te])), dim=1).numpy()[:, 1]
        rng = np.random.default_rng(42 + f)
        y_shuf = y.copy()
        y_shuf[it] = rng.permutation(y[it])
        cm = t1.BlockHead(2)
        t1.train_head(cm, X[it], y_shuf[it], nn.CrossEntropyLoss(), 42)
        with torch.no_grad():
            control_prob[te] = torch.softmax(cm(torch.tensor(X[te])), dim=1).numpy()[:, 1]

    oof_auc = auc(prob, y)
    ctl_auc = auc(control_prob, y)
    pred = (prob >= 0.5).astype(int)
    per_fold = []
    for f in range(NFOLD):
        te = np.where(fold == f)[0]
        per_fold.append({"fold": f, "n": int(len(te)),
                         "repos": len(decl["folds"][str(f)]),
                         "pos_rate": round(float(y[te].mean()), 4),
                         "auc": round(auc(prob[te], y[te]), 4),
                         "control_auc": round(auc(control_prob[te], y[te]), 4)})
    majority = max(y.mean(), 1 - y.mean())
    nd = {"distinct_predicted": int(len(set(pred.tolist()))),
          "distinct_gold": int(len(set(y.tolist())))}
    nd["pass"] = bool(nd["distinct_predicted"] >= 2 and nd["distinct_gold"] >= 2)
    gates = {
        "auc": oof_auc >= 0.70,
        "shuffled_control": ctl_auc <= 0.60,
        "nondegeneracy": nd["pass"],
        "provenance_complete": all(r.get("repo") and r.get("license") and
                                   r.get("content_sha256") for r in recs),
        "no_promotion": True,
    }
    summary = {"n": n, "repos": len({r["repo"] for r in recs}),
               "pos_rate": round(float(y.mean()), 4),
               "auc": round(oof_auc, 4), "control_auc": round(ctl_auc, 4),
               "accuracy": round(float((pred == y).mean()), 4),
               "majority_baseline": round(float(majority), 4)}
    results = {"schema": "devjev-needs-v1-results/v0",
               "unit": {"id": "devjev-needs-graph", "version": "v0"},
               "code_revision": hashlib.sha256(
                   (Path(__file__).read_bytes() + (ROOT / "p1_train.py").read_bytes())
               ).hexdigest(),
               "corpus_sha256": corpus_sha, "salt": SALT,
               "summary": summary, "per_fold": per_fold, "gates": gates,
               "nondegeneracy": nd,
               "verdict": "watch" if all(gates.values()) else "stop"}
    (out / "results.json").write_text(
        json.dumps(results, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    preds = [{"id": r["id"], "repo": r["repo"], "fold": r["fold"],
              "gold": int(y[i]), "prob": round(float(prob[i]), 6),
              "pred": int(pred[i]), "control_prob": round(float(control_prob[i]), 6)}
             for i, r in enumerate(recs)]
    (out / "predictions.json").write_text(
        json.dumps(preds, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"summary": summary, "per_fold": per_fold, "gates": gates,
                      "nondegeneracy": nd, "verdict": results["verdict"]},
                     indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
