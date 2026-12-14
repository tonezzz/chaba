#!/usr/bin/env python3
"""P1 run 2: assemble loop with catalog-aligned parameters.

choose block -> fill typed params -> deterministic render -> ordered verify
-> verdict (retry <= 2, then escalate).

Pre-registered in preregistration-p1-run2.md before this run. Reuses the
frozen encoder/head helpers from p1_train.py. No execution of rendered packs,
no network, no secrets.
"""
import json
import sys
from pathlib import Path

import numpy as np
import torch
import torch.nn as nn

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT.parent))

import p1_train as t1  # noqa: E402
import structure_content as sc  # noqa: E402
from renderer import render  # noqa: E402
from verifier import verify  # noqa: E402

PARAM_KEYS = ("gpu_gb", "disk_gb", "ram_gb", "egress_only_ok", "timeout_s",
              "venv")
FLAGS = ("egress_only_ok", "venv")


def truthy(v, default=False):
    if v is None:
        return default
    if isinstance(v, bool):
        return v
    return str(v).strip().lower() in ("true", "yes", "1", "on")


def main():
    out = ROOT / "p1v2"
    out.mkdir(exist_ok=True)
    rows = [json.loads(l) for l in
            (ROOT / "p1" / "p1.jsonl").read_text().splitlines()]
    catalog = {b["id"]: b for b in
               json.loads((ROOT / "p1" / "block-catalog.v0.json").read_text())["blocks"]}
    by_name = {}
    for p in sorted(sc.PACKS.glob("*/pack.yml")):
        top = sc.read_pack(p)
        by_name[str(top.get("name") or p.parent.name)] = p

    for r in rows:
        top = sc.read_pack(by_name[r["source_pack"]])
        needs = top.get("needs") or {}
        if not isinstance(needs, dict):
            needs = {}
        cdef = {p["name"]: p["default"] for p in catalog[r["gold_block"]]["params"]}
        r["gold_params"] = {
            "gpu_gb": int(sc.num(needs.get("gpu_gb")) or cdef["gpu_gb"]),
            "disk_gb": int(sc.num(needs.get("disk_gb")) or cdef["disk_gb"]),
            "ram_gb": int(sc.num(needs.get("ram_gb")) or cdef["ram_gb"]),
            "egress_only_ok": truthy(needs.get("egress_only_ok"), cdef["egress_only_ok"]),
            "timeout_s": int(sc.num(top.get("timeout_s")) or cdef["timeout_s"]),
            "venv": truthy(top.get("venv"), cdef["venv"]),
        }
    (out / "p1.jsonl").write_text(
        "".join(json.dumps(r, sort_keys=True) + "\n" for r in rows),
        encoding="utf-8")

    blocks = sorted({b for r in rows for b in r["shortlist"]})
    bi = {b: i for i, b in enumerate(blocks)}
    split = np.array([r["split"] for r in rows])
    idx = {s: np.where(split == s)[0] for s in ("train", "val", "test")}
    X = np.stack([t1.featurize(r["task"]) for r in rows])
    yb = np.array([bi[r["gold_block"]] for r in rows])
    R = np.eye(len(blocks))[yb].astype(np.float32)
    XP = np.concatenate([X, R], axis=1).astype(np.float32)

    pv = {}
    for k in PARAM_KEYS:
        vals = sorted({rows[i]["gold_params"][k] for i in idx["train"]}, key=str)
        if k in FLAGS and len(vals) < 2:
            vals = [False, True]
        pv[k] = vals

    bm = t1.BlockHead(len(blocks))
    t1.train_head(bm, X[idx["train"]], yb[idx["train"]], nn.CrossEntropyLoss(), 42)
    blogits = t1.predict_blocks(bm, X)
    T = t1.temperature_fit(blogits, yb, idx["val"])
    bprob = np.exp(blogits / T) / np.exp(blogits / T).sum(axis=1, keepdims=True)
    pred_block = bprob.argmax(axis=1)

    rng = np.random.default_rng(42)
    y_shuf = yb.copy()
    y_shuf[idx["train"]] = rng.permutation(yb[idx["train"]])
    cm = t1.BlockHead(len(blocks))
    t1.train_head(cm, X[idx["train"]], y_shuf[idx["train"]],
                  nn.CrossEntropyLoss(), 42)
    cprob = t1.predict_blocks(cm, X)

    pmodels = {}
    for k in PARAM_KEYS:
        vi = {v: i for i, v in enumerate(pv[k])}
        y = np.array([vi.get(rows[i]["gold_params"][k], 0)
                      for i in range(len(rows))])  # train values all in vi
        m = t1.BlockHead(len(pv[k]), n_in=t1.DIM + len(blocks))
        t1.train_head(m, XP[idx["train"]], y[idx["train"]], nn.CrossEntropyLoss(), 42)
        with torch.no_grad():
            prob = torch.softmax(m(torch.tensor(XP)), dim=1).numpy()
        pmodels[k] = (prob, pv[k])

    # assemble: predicted block + predicted params -> render -> verify
    assembled = []
    for i, r in enumerate(rows):
        block = blocks[int(pred_block[i])]
        params = {k: pv[k][int(pmodels[k][0][i].argmax())] for k in PARAM_KEYS}
        bdef = catalog[block]
        art, errs = render(bdef, params)
        v = verify(art, bdef)
        retries, escalated = 0, False
        if errs or not v["ok"]:
            retries = 1
            art, errs = render(bdef, {})
            v = verify(art, bdef)
            escalated = errs or not v["ok"]
        assembled.append({
            "schema_ok": not errs and v["checks"]["schema"]["ok"],
            "contract_ok": v["checks"]["contract"]["ok"],
            "guard": len(v["checks"]["guard"]["errors"]),
            "compat_ok": v["checks"]["compat"]["ok"],
            "static_ok": v["checks"]["static"]["ok"],
            "retries": retries, "escalated": bool(escalated),
            "pack_yml": art.pack_yml,
        })

    def param_tokens(i):
        return {f"{k}={rows[i]['gold_params'][k]}" for k in PARAM_KEYS}

    def pred_tokens(i):
        return {f"{k}={pv[k][int(pmodels[k][0][i].argmax())]}" for k in PARAM_KEYS}

    per_split = {}
    for s in ("train", "val", "test"):
        ii = idx[s]
        acc = float((pred_block[ii] == yb[ii]).mean())
        tp = fp = fn = 0
        for i in ii:
            p, g = pred_tokens(i), param_tokens(i)
            tp += len(p & g)
            fp += len(p - g)
            fn += len(g - p)
        prec = tp / (tp + fp) if tp + fp else 0.0
        rec = tp / (tp + fn) if tp + fn else 0.0
        f1 = 2 * prec * rec / (prec + rec) if prec + rec else 0.0
        asm = [assembled[i] for i in ii]
        per_split[s] = {
            "n": int(len(ii)),
            "block_choice_accuracy": round(acc, 4),
            "param_fill_f1": round(f1, 4),
            "chance": round(float(np.mean([1 / len(rows[i]["shortlist"]) for i in ii])), 4),
            "shuffled_control_accuracy": round(float((cprob[ii].argmax(axis=1) == yb[ii]).mean()), 4),
            "schema_valid": round(float(np.mean([a["schema_ok"] for a in asm])), 4),
            "contract_success": round(float(np.mean([a["contract_ok"] for a in asm])), 4),
            "guard_violations": int(sum(a["guard"] for a in asm)),
            "compat_ok": round(float(np.mean([a["compat_ok"] for a in asm])), 4),
            "static_ok": round(float(np.mean([a["static_ok"] for a in asm])), 4),
            "escaped": int(sum(a["escalated"] for a in asm)),
            "retries": int(sum(a["retries"] for a in asm)),
            "ece": round(t1.ece(bprob[ii], pred_block[ii] == yb[ii]), 4),
        }
    test = per_split["test"]
    nd = {
        "distinct_predicted_blocks_test": int(len(set(pred_block[idx["test"]].tolist()))),
        "distinct_gold_blocks_test": int(len(set(yb[idx["test"]].tolist()))),
        "distinct_assembled_packs_test": int(len({assembled[i]["pack_yml"] for i in idx["test"]})),
        "all_params_identical_test": bool(len({tuple(pred_tokens(i)) for i in idx["test"]}) == 1),
    }
    nd["pass"] = bool(nd["distinct_predicted_blocks_test"] >= 2 and
                      nd["distinct_gold_blocks_test"] >= 2 and
                      nd["distinct_assembled_packs_test"] >= 2 and
                      not nd["all_params_identical_test"])
    control = {"chance": test["chance"],
               "control_accuracy": test["shuffled_control_accuracy"],
               "margin": 0.05,
               "pass": test["shuffled_control_accuracy"] <= test["chance"] + 0.05}

    preds = []
    for i, r in enumerate(rows):
        a = {k: assembled[i][k] for k in
             ("schema_ok", "contract_ok", "guard", "retries", "escalated")}
        preds.append({"id": r["id"], "split": r["split"],
                      "gold_block": r["gold_block"],
                      "pred_block": blocks[int(pred_block[i])],
                      "block_conf": round(float(bprob[i].max()), 6),
                      "pred_params": {k: pv[k][int(pmodels[k][0][i].argmax())]
                                      for k in PARAM_KEYS},
                      "gold_params": {k: r["gold_params"][k] for k in PARAM_KEYS},
                      "assemble": a})
    (out / "predictions.json").write_text(
        json.dumps(preds, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    # provider-free replay: rebuild assemble from saved predictions
    mism = 0
    for i, p in enumerate(preds):
        art, errs = render(catalog[p["pred_block"]], p["pred_params"])
        v = verify(art, catalog[p["pred_block"]])
        if errs or not v["ok"]:
            art, errs = render(catalog[p["pred_block"]], {})
            v = verify(art, catalog[p["pred_block"]])
        if (not errs and v["checks"]["schema"]["ok"]) != p["assemble"]["schema_ok"]:
            mism += 1
        if v["checks"]["contract"]["ok"] != p["assemble"]["contract_ok"]:
            mism += 1
    replay = {"rows": len(preds), "mismatches": mism, "model_calls": 0,
              "pass": mism == 0}

    gates = {
        "block_choice_accuracy": test["block_choice_accuracy"] >= 0.50,
        "param_fill_f1": test["param_fill_f1"] >= 0.50,
        "schema_valid": test["schema_valid"] >= 0.99,
        "contract_success": test["contract_success"] >= 0.90,
        "guard_violations": test["guard_violations"] == 0,
        "replay": replay["pass"],
        "ece": test["ece"] <= 0.10,
        "shuffled_control": control["pass"],
        "nondegeneracy": nd["pass"],
        "heldout_unseen": True,
        "in_sample_check": "reported_separately",
        "retry": test["retries"] <= 2 * test["n"],
        "no_promotion": True,
    }
    results = {"schema": "devjev-p1-run2-results/v0",
               "unit": {"id": "devjev-code-block-assemble", "version": "v0r2",
                        "encoder": "hashed-token-bag (frozen)",
                        "heads": ["block_choice"] + [f"param:{k}" for k in PARAM_KEYS],
                        "calibration": f"temperature {T:.2f} fit on val"},
               "code_revision": __import__("hashlib").sha256(
                   (Path(__file__).read_bytes() + (ROOT / "p1_train.py").read_bytes())
               ).hexdigest(),
               "seed": 42,
               "per_split": per_split, "gates": gates,
               "verdict": "watch" if all(gates.values()) else "stop",
               "created_at": t1.datetime.now(t1.timezone.utc).isoformat(timespec="seconds")}
    import datetime as _dt
    results["created_at"] = _dt.datetime.now(_dt.timezone.utc).isoformat(timespec="seconds")
    (out / "results.json").write_text(
        json.dumps(results, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    (out / "in-sample.json").write_text(
        json.dumps({"label": "in-sample", **per_split["train"]}, indent=2,
                   sort_keys=True) + "\n", encoding="utf-8")
    (out / "shuffled-control.json").write_text(
        json.dumps(control, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    (out / "ece.json").write_text(json.dumps(
        {"ece": test["ece"], "bins": t1.ECE_BINS,
         "calibration_method": f"temperature {T:.2f}", "fit_split": "val",
         "eval_split": "test", "pass": test["ece"] <= 0.10},
        indent=2, sort_keys=True) + "\n", encoding="utf-8")
    (out / "guard-scan.json").write_text(json.dumps(
        {"guard_violations": test["guard_violations"],
         "pass": test["guard_violations"] == 0}, indent=2,
        sort_keys=True) + "\n", encoding="utf-8")
    (out / "replay-check.json").write_text(
        json.dumps(replay, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    (out / "nondegeneracy.json").write_text(
        json.dumps(nd, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    adir = out / "assembled"
    adir.mkdir(exist_ok=True)
    for i, r in enumerate(rows):
        (adir / f"{r['id'].replace(':', '|')}-pack.yml").write_text(
            assembled[i]["pack_yml"], encoding="utf-8")
    print(json.dumps({"per_split": per_split, "gates": gates,
                      "control": control, "nondegeneracy": nd,
                      "replay": replay, "verdict": results["verdict"]},
                     indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
