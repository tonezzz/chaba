#!/usr/bin/env python3
"""P1 run 28: designer-consistency check (new unit devjev-requirement-validate).

Pre-registered in preregistration-p1-run28-designer-consistency.md before this
run. For each real pack: two candidate requirement lines, one real and one
with exactly one mutated fact; choose A or B. Balanced by construction.
No network, no secrets.
"""
import hashlib
import json
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np
import torch
import torch.nn as nn

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

import p1_train as t1  # noqa: E402
from p1_run26 import parse_requirement  # noqa: E402

SALT = "devjev-designer-cv-20261214"
NFOLD = 5
TIMEOUTS = ("short", "medium", "long", "default")


def fold_of(pack: str) -> int:
    return int(hashlib.sha256((pack + SALT).encode()).hexdigest()[:2], 16) % NFOLD


def canonical(f) -> str:
    needs = ", ".join(f["needs"]) if f["needs"] else "none"
    return (f"Pack requirement: needs {needs}; timeout class {f['tc']}; "
            f"fetch count {f['nf']}; artifact count {f['na']}")


def mutations(f):
    out = []
    g = dict(f); g["nf"] += 1; out.append(("fetch+1", g))
    g = dict(f); g["na"] += 1; out.append(("artifact+1", g))
    g = dict(f); g["tc"] = TIMEOUTS[(TIMEOUTS.index(f["tc"]) + 1) % len(TIMEOUTS)] if f["tc"] in TIMEOUTS else "medium"
    out.append(("timeout-class", g))
    g = dict(f)
    if f["needs"]:
        g["needs"] = f["needs"][1:]
    else:
        g["needs"] = ["disk_gb"]
    out.append(("need-key", g))
    return out


def main():
    out = ROOT / "p1v28"
    out.mkdir(exist_ok=True)
    rows = [json.loads(l) for l in
            (ROOT / "p1s5" / "p1.jsonl").read_text().splitlines()]
    packs = defaultdict(list)
    for r in rows:
        if ":stage" in r["id"]:
            packs[r["source_pack"]].append(r)
    clock = defaultdict(list)
    for r in rows:
        if ":mask" in r["id"]:
            clock[r["source_pack"]].append(r)

    examples = []
    for pack in sorted(packs):
        seq_rows = sorted(packs[pack], key=lambda r: int(r["id"].split(":stage")[1]))
        seq = [r["gold_block"] for r in seq_rows]
        head = seq_rows[0]["task"].split(". So far:")[0]
        facts = parse_requirement(head)
        if facts is None:
            continue
        params = seq_rows[0]["gold_params"]
        ptext = ", ".join(f"{k}={params[k]}" for k in
                          ("gpu_gb", "disk_gb", "ram_gb", "egress_only_ok", "timeout_s", "venv"))
        base = (f"Pack facts: Pack sequence ({len(seq)} stages): {' > '.join(seq)}. "
                f"Pack params: {ptext}.")
        rng = np.random.default_rng(int(hashlib.sha256(pack.encode()).hexdigest()[:8], 16))
        for mname, g in mutations(facts):
            cand = {"A": canonical(facts), "B": canonical(g)}
            if rng.integers(2):
                cand = {"A": cand["B"], "B": cand["A"]}
                gold = "B"
            else:
                gold = "A"
            task = (f"{base} Candidate A: {cand['A']}. Candidate B: {cand['B']}. "
                    f"Which candidate is the correct requirement for this pack? Answer A or B.")
            examples.append({"id": f"{pack}:{mname}", "pack": pack,
                             "mutation": mname, "task": task,
                             "gold_block": gold, "fold": fold_of(pack)})
    (out / "examples.json").write_text(
        json.dumps(examples, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    X = np.stack([t1.featurize(e["task"]) for e in examples])
    y = np.array([0 if e["gold_block"] == "A" else 1 for e in examples])
    fold = np.array([e["fold"] for e in examples])
    n = len(examples)
    prob = np.zeros(n)
    control_pred = np.zeros(n, dtype=int)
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
        control_pred[te] = t1.predict_blocks(cm, X[te]).argmax(axis=1)

    pred = (prob >= 0.5).astype(int)
    ok = pred == y
    per_fold = []
    for f in range(NFOLD):
        te = np.where(fold == f)[0]
        per_fold.append({"fold": f, "n": int(len(te)),
                         "packs": len({examples[i]["pack"] for i in te}),
                         "accuracy": round(float(ok[te].mean()), 4),
                         "control": round(float((control_pred[te] == y[te]).mean()), 4)})
    accs = [p["accuracy"] for p in per_fold]
    summary = {"n": n, "packs": len({e["pack"] for e in examples}),
               "accuracy": round(float(ok.mean()), 4),
               "mean_fold": round(float(np.mean(accs)), 4),
               "std_fold": round(float(np.std(accs)), 4),
               "control_accuracy": round(float((control_pred == y).mean()), 4),
               "chance": 0.5}
    nd = {"distinct_predicted": int(len(set(pred.tolist()))),
          "distinct_gold": int(len(set(y.tolist())))}
    nd["pass"] = bool(nd["distinct_predicted"] >= 2 and nd["distinct_gold"] >= 2)
    gates = {"accuracy": summary["accuracy"] >= 0.60,
             "control": summary["control_accuracy"] <= 0.55,
             "nondegeneracy": nd["pass"], "no_promotion": True}
    results = {"schema": "devjev-p1-run28-results/v0",
               "unit": {"id": "devjev-requirement-validate", "version": "v0"},
               "code_revision": hashlib.sha256(
                   (Path(__file__).read_bytes() + (ROOT / "p1_train.py").read_bytes())
               ).hexdigest(),
               "salt": SALT, "summary": summary, "per_fold": per_fold,
               "gates": gates, "nondegeneracy": nd,
               "verdict": "watch" if all(gates.values()) else "stop"}
    (out / "results.json").write_text(
        json.dumps(results, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    preds = [{"id": e["id"], "pack": e["pack"], "mutation": e["mutation"],
              "fold": e["fold"], "gold": e["gold_block"],
              "pred": "A" if pred[i] == 0 else "B",
              "prob_B": round(float(prob[i]), 6)}
             for i, e in enumerate(examples)]
    (out / "predictions.json").write_text(
        json.dumps(preds, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"summary": summary, "per_fold": per_fold, "gates": gates,
                      "nondegeneracy": nd, "verdict": results["verdict"]},
                     indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
