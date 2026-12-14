#!/usr/bin/env python3
"""P1 run 30: standalone param-fill unit (devjev-param-fill v0).

Pre-registered in preregistration-p1-run30-param-unit.md before this run.
Input includes the GOLD block; one head per parameter key; same folds as the
assemble unit. 16a's joint predictions are the reference baseline only.
No network, no secrets.
"""
import hashlib
import json
import sys
from pathlib import Path

import numpy as np
import torch
import torch.nn as nn

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

import p1_train as t1  # noqa: E402
from runio import run_dir  # noqa: E402
from p1_run16a import fold_of, micro_f1  # noqa: E402

PARAM_KEYS = ("gpu_gb", "disk_gb", "ram_gb", "egress_only_ok", "timeout_s", "venv")
NFOLD = 5
NUMERIC = {"gpu_gb", "disk_gb", "ram_gb", "timeout_s"}


def main():
    out = run_dir("p1v30")
    out.mkdir(exist_ok=True)
    rows = [json.loads(l) for l in
            (ROOT / "p1s5" / "p1.jsonl").read_text().splitlines()]
    catalog = {b["id"]: b for b in
               json.loads((ROOT / "p1s5" / "block-catalog.json").read_text())["blocks"]}
    blocks = sorted({b for r in rows for b in r["shortlist"]})
    bi = {b: i for i, b in enumerate(blocks)}
    X = np.stack([t1.featurize(r["task"]) for r in rows])
    Rg = np.eye(len(blocks))[[bi[r["gold_block"]] for r in rows]].astype(np.float32)
    XP = np.concatenate([X, Rg], axis=1).astype(np.float32)
    fold = np.array([fold_of(r["source_pack"]) for r in rows])
    n = len(rows)

    pred = {k: np.zeros(n, dtype=object) for k in PARAM_KEYS}
    ctrl = {k: np.zeros(n, dtype=object) for k in PARAM_KEYS}
    for f in range(NFOLD):
        te = np.where(fold == f)[0]
        it = np.where(fold != f)[0]
        rng = np.random.default_rng(42 + f)
        for k in PARAM_KEYS:
            pv = sorted({rows[i]["gold_params"][k] for i in it}, key=str)
            if k in ("egress_only_ok", "venv") and len(pv) < 2:
                pv = [False, True]
            vi = {v: i for i, v in enumerate(pv)}
            y = np.array([vi.get(rows[i]["gold_params"][k], 0) for i in range(n)])
            m = t1.BlockHead(len(pv), n_in=t1.DIM + len(blocks))
            t1.train_head(m, XP[it], y[it], nn.CrossEntropyLoss(), 42)
            with torch.no_grad():
                pp = torch.softmax(m(torch.tensor(XP[te])), dim=1).numpy()
            for j, i in enumerate(te):
                pred[k][i] = pv[int(pp[j].argmax())]
            y_shuf = y.copy()
            y_shuf[it] = rng.permutation(y[it])
            cm = t1.BlockHead(len(pv), n_in=t1.DIM + len(blocks))
            t1.train_head(cm, XP[it], y_shuf[it], nn.CrossEntropyLoss(), 42)
            with torch.no_grad():
                cp = torch.softmax(cm(torch.tensor(XP[te])), dim=1).numpy()
            for j, i in enumerate(te):
                ctrl[k][i] = pv[int(cp[j].argmax())]

    per_key = {}
    for k in PARAM_KEYS:
        ok = np.array([pred[k][i] == rows[i]["gold_params"][k] for i in range(n)])
        ck = np.array([ctrl[k][i] == rows[i]["gold_params"][k] for i in range(n)])
        entry = {"accuracy": round(float(ok.mean()), 4),
                 "control": round(float(ck.mean()), 4)}
        if k in NUMERIC:
            diffs = np.array([abs(float(pred[k][i]) - float(rows[i]["gold_params"][k]))
                              for i in range(n)])
            entry["mae"] = round(float(diffs.mean()), 3)
            brange = {bid: {p["name"]: (p.get("min"), p.get("max"))
                            for p in b.get("params", [])}
                      for bid, b in catalog.items()}
            inr = 0
            for i in range(n):
                lo, hi = brange.get(rows[i]["gold_block"], {}).get(k, (None, None))
                p = float(pred[k][i])
                inr += 1 if lo is None else int(lo <= p <= hi)
            entry["in_range_rate"] = round(inr / n, 4)
        per_key[k] = entry
    macro = round(float(np.mean([per_key[k]["accuracy"] for k in PARAM_KEYS])), 4)
    ctrl_macro = round(float(np.mean([per_key[k]["control"] for k in PARAM_KEYS])), 4)

    ref = json.load(open(ROOT / "p1v16a" / "predictions.json"))
    ref_key = {}
    for k in PARAM_KEYS:
        ref_key[k] = round(float(np.mean([p["pred_params"][k] == p["gold_params"][k]
                                         for p in ref])), 4)
    ref_macro = round(float(np.mean(list(ref_key.values()))), 4)

    nd = {"distinct_predictions_max": int(max(len(set(pred[k].tolist()))
                                              for k in PARAM_KEYS))}
    nd["pass"] = nd["distinct_predictions_max"] >= 2
    gates = {"macro_exact": macro >= 0.75, "control_macro": ctrl_macro <= 0.55,
             "nondegeneracy": nd["pass"], "no_promotion": True}
    summary = {"n": n, "macro_exact": macro, "control_macro": ctrl_macro,
               "ref_16a_macro": ref_macro}
    results = {"schema": "devjev-p1-run30-results/v0",
               "unit": {"id": "devjev-param-fill", "version": "v0"},
               "code_revision": hashlib.sha256(
                   (Path(__file__).read_bytes() + (ROOT / "p1_train.py").read_bytes())
               ).hexdigest(),
               "summary": summary, "per_key": per_key,
               "reference_16a_per_key": ref_key,
               "gates": gates, "nondegeneracy": nd,
               "verdict": "watch" if all(gates.values()) else "stop"}
    (out / "results.json").write_text(
        json.dumps(results, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    preds = [{"id": rows[i]["id"],
              "gold": {k: rows[i]["gold_params"][k] for k in PARAM_KEYS},
              "pred": {k: pred[k][i] for k in PARAM_KEYS},
              "control": {k: ctrl[k][i] for k in PARAM_KEYS}} for i in range(n)]
    (out / "predictions.json").write_text(
        json.dumps(preds, indent=2, sort_keys=True, default=str) + "\n", encoding="utf-8")
    print(json.dumps({"summary": summary, "per_key": per_key,
                      "reference_16a_per_key": ref_key, "gates": gates,
                      "nondegeneracy": nd, "verdict": results["verdict"]},
                     indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
