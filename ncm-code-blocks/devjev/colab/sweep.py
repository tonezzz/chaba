#!/usr/bin/env python3
"""EXPLORATORY hyperparameter sweep for the DevJev assemble unit (for Colab).

NOT a result and NOT a pre-registered run. Any configuration that looks good
here MUST be confirmed by a new pre-registered run against 16a (full gates,
paired comparison) before it is claimed. No spend, no promotion, no adoption.

Same frozen hashed encoder and the same grouped 5-fold split (salt from every
P1 run) as the assemble unit; only `hidden` and `dropout` vary. Block choice
only (no params, no walk) to keep the sweep cheap on a free runtime.
"""
import argparse
import hashlib
import json
import sys
from pathlib import Path

import numpy as np
import torch
import torch.nn as nn

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import p1_train as t1  # noqa: E402

SALT = "devjev-p1-cv-20261205"
NFOLD = 5
GRID = {"hidden": [64, 128, 256], "dropout": [0.2, 0.3, 0.5]}
REFERENCE_RUN16A = 0.6898


def fold_of(pack: str) -> int:
    return int(hashlib.sha256((pack + SALT).encode()).hexdigest()[:2], 16) % NFOLD


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default="p1s5")
    ap.add_argument("--out", default="colab-sweep")
    args = ap.parse_args()
    data = ROOT / args.data
    rows = [json.loads(l) for l in (data / "p1.jsonl").read_text().splitlines()]
    blocks = sorted({b for r in rows for b in r["shortlist"]})
    bi = {b: i for i, b in enumerate(blocks)}
    X = np.stack([t1.featurize(r["task"]) for r in rows]).astype(np.float32)
    y = np.array([bi[r["gold_block"]] for r in rows])
    fold = np.array([fold_of(r["source_pack"]) for r in rows])

    results = []
    for hidden in GRID["hidden"]:
        for dropout in GRID["dropout"]:
            t1.HIDDEN, t1.DROPOUT = hidden, dropout
            pred = np.zeros(len(rows), dtype=int)
            for f in range(NFOLD):
                te = np.where(fold == f)[0]
                it = np.where(fold != f)[0]
                m = t1.BlockHead(len(blocks))
                t1.train_head(m, X[it], y[it], nn.CrossEntropyLoss(), 42)
                pred[te] = t1.predict_blocks(m, X[te]).argmax(axis=1)
            acc = round(float((pred == y).mean()), 4)
            results.append({"hidden": hidden, "dropout": dropout,
                            "oof_accuracy": acc})
            print(f"hidden={hidden} dropout={dropout} oof={acc}", flush=True)

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    payload = {
        "label": ("EXPLORATORY -- not a result; any winner needs a new "
                  "pre-registered run against 16a with full gates"),
        "grid": GRID, "salt": SALT, "nfolds": NFOLD,
        "reference_run16a_block_accuracy": REFERENCE_RUN16A,
        "results": sorted(results, key=lambda r: -r["oof_accuracy"]),
    }
    (out / "sweep.json").write_text(
        json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print("best (exploratory only):", payload["results"][0])


if __name__ == "__main__":
    main()
