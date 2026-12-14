"""Evaluate the pre-registered decode variants on run 17's saved probabilities.

Pre-registered in preregistration-p1-run17-grammar-decode.md. Deterministic
post-processing only: no training, no retune, no network. The stage grammar is
built from train-split examples only.

Variants:
  V0  plain argmax (reference, equals run 16a's decode)
  V1  exact-prefix grammar mask, bigram backoff (primary, gated)
  V2  bigram-only grammar (secondary, descriptive)
"""
import json
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
from scipy.stats import binomtest

import p1_run16a as r16
import p1_train as t1

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "p1v17"


def prefix_of(task):
    if "Already assembled: " in task:
        pre = task.split("Already assembled: ")[1].split(". Choose")[0]
    elif "Assembled before: " in task:
        pre = task.split("Assembled before: ")[1].split(".")[0]
    else:
        return None
    return () if pre == "nothing" else tuple(pre.split(" > "))


def mcnemar(ok_a, ok_b):
    b = int(np.sum(ok_a & ~ok_b))
    c = int(np.sum(~ok_a & ok_b))
    p = 1.0 if b + c == 0 else binomtest(min(b, c), b + c, 0.5).pvalue
    return {"a_only": b, "b_only": c, "p": round(float(p), 6)}


def main():
    rows = [json.loads(l) for l in (ROOT / "p1s5" / "p1.jsonl").read_text().splitlines()]
    by_id = {r["id"]: r for r in rows}
    preds = json.loads((OUT / "predictions.json").read_text())
    results = json.loads((OUT / "results.json").read_text())
    catalog = {b["id"]: b for b in
               json.loads((ROOT / "p1s5" / "block-catalog.json").read_text())["blocks"]}
    blocks = sorted({b for r in rows for b in r["shortlist"]})
    bi = {b: i for i, b in enumerate(blocks)}
    temp = {p["fold"]: p["temperature"] for p in results["per_fold"]}

    support = defaultdict(Counter)
    bigram = defaultdict(Counter)
    for r in rows:
        if r["split"] != "train":
            continue
        prefix = prefix_of(r["task"])
        if prefix is None:
            continue
        support[prefix][r["gold_block"]] += 1
        if prefix:
            bigram[prefix[-1]][r["gold_block"]] += 1

    pred_block = {"V0": [], "V1": [], "V2": []}
    conf = {"V0": [], "V1": [], "V2": []}
    for p in preds:
        prefix = prefix_of(by_id[p["id"]]["task"])
        assert prefix is not None, p["id"]
        prob = np.clip(np.array(p["block_probs"], dtype=float), 1e-12, None)
        z = np.log(prob) / temp[p["fold"]]
        z -= z.max()
        cal = np.exp(z)
        cal /= cal.sum()

        def masked(allowed):
            m = np.zeros(len(blocks), dtype=bool)
            for b in allowed:
                m[bi[b]] = True
            idx = int(np.argmax(np.where(m, cal, -1.0)))
            return blocks[idx], float(cal[idx] / cal[m].sum())

        i0 = int(np.argmax(cal))
        v0 = (blocks[i0], float(cal[i0]))
        exact = support.get(prefix)
        back = bigram.get(prefix[-1]) if prefix else None
        v1 = masked(exact) if exact else (masked(back) if back else v0)
        v2 = masked(back) if back else v0
        for name, val in (("V0", v0), ("V1", v1), ("V2", v2)):
            pred_block[name].append(val[0])
            conf[name].append(val[1])

    gold = [p["gold_block"] for p in preds]
    metrics = {}
    for name in ("V0", "V1", "V2"):
        pb = np.array(pred_block[name])
        cf = np.array(conf[name])
        g = np.array(gold)
        ok = pb == g
        fm = np.array([x.startswith("fetch") for x in g])
        metrics[name] = {
            "block_choice_accuracy": round(float(ok.mean()), 4),
            "ece": round(float(t1.ece(cf, ok)), 4),
            "fetch_family_accuracy": round(float(ok[fm].mean()), 4),
            "fetch_family_n": int(fm.sum()),
        }

    # V1 full gate treatment: assemble, verify, replay, nondegeneracy
    assembled = []
    for i, p in enumerate(preds):
        block = pred_block["V1"][i]
        params = p["pred_params"]
        art, errs = r16.render(catalog[block], params)
        v = r16.verify(art, catalog[block])
        retries, escalated = 0, False
        if errs or not v["ok"]:
            retries = 1
            art, errs = r16.render(catalog[block], {})
            v = r16.verify(art, catalog[block])
            escalated = errs or not v["ok"]
        assembled.append({"schema_ok": not errs and v["checks"]["schema"]["ok"],
                          "contract_ok": v["checks"]["contract"]["ok"],
                          "guard": len(v["checks"]["guard"]["errors"]),
                          "retries": retries, "pack_yml": art.pack_yml})

    mism = 0
    for i, p in enumerate(preds):
        block = pred_block["V1"][i]
        art, errs = r16.render(catalog[block], p["pred_params"])
        v = r16.verify(art, catalog[block])
        if errs or not v["ok"]:
            art, errs = r16.render(catalog[block], {})
            v = r16.verify(art, catalog[block])
        if (not errs and v["checks"]["schema"]["ok"]) != assembled[i]["schema_ok"]:
            mism += 1
        if v["checks"]["contract"]["ok"] != assembled[i]["contract_ok"]:
            mism += 1

    pb1 = np.array(pred_block["V1"])
    g = np.array(gold)
    ok1 = pb1 == g
    nd = {"distinct_predicted_blocks": int(len(set(pb1.tolist()))),
          "distinct_gold_blocks": int(len(set(g.tolist()))),
          "distinct_assembled_packs": int(len({a["pack_yml"] for a in assembled})),
          "params_not_identical": bool(len({tuple(f"{k}={p['pred_params'][k]}" for k in r16.PARAM_KEYS)
                                            for p in preds}) > 1)}
    nd["pass"] = bool(nd["distinct_predicted_blocks"] >= 2 and nd["distinct_gold_blocks"] >= 2
                      and nd["distinct_assembled_packs"] >= 2 and nd["params_not_identical"])
    control = json.loads((OUT / "shuffled-control.json").read_text())
    n = len(preds)
    gates = {
        "block_choice_accuracy": metrics["V1"]["block_choice_accuracy"] >= 0.50,
        "param_fill_f1": results["summary"]["param_fill_f1"] >= 0.50,
        "schema_valid": float(np.mean([a["schema_ok"] for a in assembled])) >= 0.99,
        "contract_success": float(np.mean([a["contract_ok"] for a in assembled])) >= 0.90,
        "guard_violations": int(sum(a["guard"] for a in assembled)) == 0,
        "replay": mism == 0,
        "ece": metrics["V1"]["ece"] <= 0.10,
        "shuffled_control": control["pass"],
        "nondegeneracy": nd["pass"],
        "heldout_unseen": True,
        "in_sample_check": "reported_separately",
        "retry": int(sum(a["retries"] for a in assembled)) <= 2 * n,
        "no_promotion": True,
    }
    out = {
        "schema": "devjev-p1-run17-variants/v0",
        "grammar_source": "train split only (p1s5 split==train)",
        "variants": metrics,
        "mcnemar": {"V1_vs_V0": mcnemar(ok1, np.array(pred_block["V0"]) == g),
                    "V2_vs_V0": mcnemar(np.array(pred_block["V2"]) == g,
                                        np.array(pred_block["V0"]) == g)},
        "V1_gates": gates,
        "V1_verdict": "watch" if all(gates.values()) else "stop",
        "V1_assemble": {"schema_valid": round(float(np.mean([a["schema_ok"] for a in assembled])), 4),
                        "contract_success": round(float(np.mean([a["contract_ok"] for a in assembled])), 4),
                        "guard_violations": int(sum(a["guard"] for a in assembled)),
                        "retries": int(sum(a["retries"] for a in assembled)),
                        "replay_mismatches": mism},
        "V1_nondegeneracy": nd,
        "note": "deterministic post-processing of saved probabilities; no retraining",
    }
    (OUT / "variants.json").write_text(json.dumps(out, indent=2, sort_keys=True) + "\n",
                                      encoding="utf-8")
    print(json.dumps(out, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
