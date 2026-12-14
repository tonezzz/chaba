#!/usr/bin/env python3
"""Read-only diagnostics on saved P1 predictions (no retraining, no gates).

Compares run 7 (temperature) and run 8 (isotonic) on the same 606 examples:

1. McNemar's paired test on block-choice correctness (statsmodels).
2. Paired bootstrap CI for the accuracy difference.
3. ECE cross-check: our implementation vs torchmetrics BinaryCalibrationError
   on (confidence, correctness), plus a bootstrap CI for each run's ECE.

Run with the project venv (statsmodels, torchmetrics):
  .venv/bin/python diagnostics.py
"""
import json
from pathlib import Path

import numpy as np
from scipy.stats import binomtest
from statsmodels.sandbox.stats.runs import mcnemar
from torchmetrics.classification import BinaryCalibrationError

import p1_train as t1

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "diagnostics-run7-vs-run8.json"
BOOT = 10000
SEED = 42


def load(run):
    rows = json.loads((ROOT / run / "predictions.json").read_text())
    return {r["id"]: r for r in rows}


def ece_bootstrap(conf, correct, n_boot=BOOT, seed=SEED):
    rng = np.random.default_rng(seed)
    n = len(conf)
    vals = []
    for _ in range(n_boot):
        i = rng.integers(0, n, n)
        vals.append(t1.ece(np.stack([conf[i], 1 - conf[i]], axis=1), correct[i]))
    return [round(float(np.percentile(vals, q)), 4) for q in (2.5, 50, 97.5)]


def main():
    r7, r8 = load("p1v7"), load("p1v8")
    ids = sorted(r7)
    assert set(ids) == set(r8), "run 7 and run 8 must cover the same example ids"
    gold = np.array([r7[i]["gold_block"] for i in ids])
    ok7 = np.array([r7[i]["pred_block"] == r7[i]["gold_block"] for i in ids])
    ok8 = np.array([r8[i]["pred_block"] == r8[i]["gold_block"] for i in ids])
    conf7 = np.array([r7[i]["block_conf"] for i in ids])
    conf8 = np.array([r8[i]["block_conf"] for i in ids])
    folds = np.array([r7[i]["fold"] for i in ids])

    # 1. McNemar on paired correctness.
    b = int(np.sum(ok7 & ~ok8))   # run 7 right, run 8 wrong
    c = int(np.sum(~ok7 & ok8))   # run 7 wrong, run 8 right
    table = [[int(np.sum(ok7 & ok8)), b], [c, int(np.sum(~ok7 & ~ok8))]]
    stat, p = mcnemar(np.array(table), exact=True, correction=True)
    mcn = {"table_rows_run7_correct_wrong_cols_run8": table,
           "discordant_7only": b, "discordant_8only": c,
           "statistic": round(float(stat), 4), "p_value": round(float(p), 4),
           "significant_at_0.05": bool(p <= 0.05)}

    # 2. Paired bootstrap of the accuracy difference (run 8 - run 7).
    rng = np.random.default_rng(SEED)
    diffs = []
    n = len(ids)
    for _ in range(BOOT):
        i = rng.integers(0, n, n)
        diffs.append(ok8[i].mean() - ok7[i].mean())
    acc_ci = [round(float(np.percentile(diffs, q)), 4) for q in (2.5, 50, 97.5)]

    # 3. ECE cross-check against torchmetrics.
    correct8 = ok8.astype(int)
    tm_ece = float(BinaryCalibrationError(n_bins=t1.ECE_BINS, norm="l1")(
        __import__("torch").tensor(conf8, dtype=__import__("torch").float32),
        __import__("torch").tensor(correct8, dtype=__import__("torch").int32)))
    our7 = t1.ece(np.stack([conf7, 1 - conf7], axis=1), ok7)
    our8 = t1.ece(np.stack([conf8, 1 - conf8], axis=1), ok8)
    ece = {"run7_ours": round(float(our7), 4), "run8_ours": round(float(our8), 4),
           "run8_torchmetrics_binary_calibration_error": round(tm_ece, 4),
           "absolute_difference": round(abs(tm_ece - our8), 4),
           "run7_bootstrap_95ci": ece_bootstrap(conf7, ok7),
           "run8_bootstrap_95ci": ece_bootstrap(conf8, ok8),
           "per_fold_run8_ours": {str(int(f)): round(float(t1.ece(
               np.stack([conf8[folds == f], 1 - conf8[folds == f]], axis=1), ok8[folds == f])), 4)
               for f in range(5)}}

    res = {"schema": "devjev-p1-diagnostics-run7-vs-run8/v0",
           "n": n, "accuracy_run7": round(float(ok7.mean()), 4),
           "accuracy_run8": round(float(ok8.mean()), 4),
           "accuracy_difference_8_minus_7_bootstrap_95ci": acc_ci,
           "mcnemar": mcn, "ece": ece,
           "note": "read-only analysis of saved predictions; no retraining, no gate changes"}
    OUT.write_text(json.dumps(res, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(res, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
