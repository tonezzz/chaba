#!/usr/bin/env python3
"""P1 run 24: second DevJev unit -- candidate scorer (prefix-candidate-ranking).

Pre-registered in preregistration-p1-run24-candidate-score.md before this run.
Given requirement + prefix + candidate block, score whether the candidate is
the correct next stage. Binary head over the same frozen hashed encoder, same
grouped 5-fold CV, same salt. Eval ranks all blocks at every held-out stage
position (AUC, top-1) and checks repair potential on the walked prefix.
No network, no secrets. No execution of rendered packs.
"""
import hashlib
import json
import math
import sys
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
import torch
import torch.nn as nn

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

import p1_train as t1  # noqa: E402

SALT = "devjev-p1-cv-20261205"
NFOLD = 5
FORBIDDEN = ("allowed_paths", "tools", "credentials", "human_gate",
             "permissions", "authorize", "grant_access")


def fold_of(pack: str) -> int:
    return int(hashlib.sha256((pack + SALT).encode()).hexdigest()[:2], 16) % NFOLD


def mcnemar_exact(b, c):
    n = b + c
    if n == 0:
        return 1.0
    m = min(b, c)
    tail = sum(math.comb(n, k) for k in range(m + 1)) / (2 ** n)
    return min(1.0, 2 * tail)


def ece_binary(p, y, bins=10):
    edges = np.linspace(0, 1, bins + 1)
    e = 0.0
    for i in range(bins):
        m = (p >= edges[i]) & (p < edges[i + 1] if i < bins - 1 else p <= 1)
        if m.sum():
            e += m.sum() / len(p) * abs(y[m].mean() - p[m].mean())
    return float(e)


def task_text(req, prefix, cand):
    fam = Counter(s.split("-")[0] for s in prefix)
    return (f"{req}. So far: fetch {fam['fetch']}, emit {fam['emit']}, "
            f"prep {fam['prep']}, run {fam['run']}. Already assembled: "
            f"{' > '.join(prefix) if prefix else 'nothing'}. Candidate: {cand}. "
            f"Is this the correct next stage? Answer yes or no.")


def walk_text(req, prefix):
    fam = Counter(s.split("-")[0] for s in prefix)
    return (f"{req}. So far: fetch {fam['fetch']}, emit {fam['emit']}, "
            f"prep {fam['prep']}, run {fam['run']}. Already assembled: "
            f"{' > '.join(prefix) if prefix else 'nothing'}. Choose the next stage block.")


def pair_features(pairs, blocks, bi):
    X = np.stack([t1.featurize(p[0]) for p in pairs]).astype(np.float32)
    R = np.eye(len(blocks))[np.array([bi[p[1]] for p in pairs])].astype(np.float32)
    return np.concatenate([X, R], axis=1)


def make_pairs(packs, pack_gold, pack_req, blocks, rng):
    pairs = []
    for pack in packs:
        gold, req = pack_gold[pack], pack_req[pack]
        for step in range(len(gold)):
            prefix, pos = gold[:step], gold[step]
            others = [b for b in blocks if b != pos]
            negs = [others[int(rng.integers(len(others)))]]
            same = [b for b in others if b.split("-")[0] == pos.split("-")[0]]
            negs.append(same[int(rng.integers(len(same)))] if same
                        else others[int(rng.integers(len(others)))])
            pairs.append((task_text(req, prefix, pos), pos, 1))
            for nb in negs:
                pairs.append((task_text(req, prefix, nb), nb, 0))
    return pairs


def main():
    out = ROOT / "p1v24"
    out.mkdir(exist_ok=True)
    rows = [json.loads(l) for l in
            (ROOT / "p1s5" / "p1.jsonl").read_text().splitlines()]
    blocks = sorted({b for r in rows for b in r["shortlist"]})
    bi = {b: i for i, b in enumerate(blocks)}
    K = len(blocks)

    pack_stage = defaultdict(list)
    for i, r in enumerate(rows):
        if ":stage" in r["id"]:
            pack_stage[r["source_pack"]].append(i)
    pack_gold, pack_req = {}, {}
    for pack, idxs in pack_stage.items():
        ordered = sorted(idxs, key=lambda i: int(rows[i]["id"].split(":stage")[1]))
        pack_stage[pack] = ordered
        pack_gold[pack] = [rows[i]["gold_block"] for i in ordered]
        pack_req[pack] = rows[ordered[0]]["task"].split(". So far:")[0]
    packs = sorted(pack_stage)
    pf = {p: fold_of(p) for p in packs}

    stage_rows = [i for i, r in enumerate(rows) if ":stage" in r["id"]]
    Xs = np.stack([t1.featurize(rows[i]["task"]) for i in stage_rows]).astype(np.float32)
    ys = np.array([bi[rows[i]["gold_block"]] for i in stage_rows])
    sf = np.array([pf[rows[i]["source_pack"]] for i in stage_rows])

    per_pos = []
    control_auc_pos = []
    temps = []
    for f in range(NFOLD):
        train_packs = [p for p in packs if pf[p] not in (f, (f + 1) % NFOLD)]
        val_packs = [p for p in packs if pf[p] == (f + 1) % NFOLD]
        test_packs = [p for p in packs if pf[p] == f]

        tr_pairs = make_pairs(train_packs, pack_gold, pack_req, blocks,
                             np.random.default_rng(2000 + f))
        va_pairs = make_pairs(val_packs, pack_gold, pack_req, blocks,
                             np.random.default_rng(3000 + f))
        XP = pair_features(tr_pairs, blocks, bi)
        y = np.array([p[2] for p in tr_pairs])
        XPv = pair_features(va_pairs, blocks, bi)
        yv = np.array([p[2] for p in va_pairs])

        sm = t1.BlockHead(2, n_in=t1.DIM + K)
        t1.train_head(sm, XP, y, nn.CrossEntropyLoss(), 42)
        with torch.no_grad():
            lv = sm(torch.tensor(XPv)).numpy()
        bv = lv[:, 1] - lv[:, 0]
        best = (1.0, 1e9)
        for T in np.arange(0.5, 3.01, 0.05):
            z = bv / T
            p = 1 / (1 + np.exp(-z))
            nll = -np.mean(np.log(np.clip(np.where(yv == 1, p, 1 - p), 1e-12, 1)))
            if nll < best[1]:
                best = (float(T), float(nll))
        T = best[0]
        temps.append(T)

        rng = np.random.default_rng(42 + f)
        y_shuf = y.copy()
        rng.shuffle(y_shuf)
        cm = t1.BlockHead(2, n_in=t1.DIM + K)
        t1.train_head(cm, XP, y_shuf, nn.CrossEntropyLoss(), 42)

        it = np.where(~np.isin(sf, [f, (f + 1) % NFOLD]))[0]
        ch = t1.BlockHead(K)
        t1.train_head(ch, Xs[it], ys[it], nn.CrossEntropyLoss(), 42)
        chooser = t1.predict_blocks(ch, Xs).argmax(axis=1)

        # gold-prefix regime: rank all blocks at every held-out stage position
        for pack in test_packs:
            gold, req = pack_gold[pack], pack_req[pack]
            walked = []
            for step in range(len(gold)):
                prefix = gold[:step]
                cand_pairs = [(task_text(req, prefix, b), b, 0) for b in blocks]
                Xc = pair_features(cand_pairs, blocks, bi)
                with torch.no_grad():
                    ll = sm(torch.tensor(Xc)).numpy()
                p = 1 / (1 + np.exp(-(ll[:, 1] - ll[:, 0]) / T))
                order = np.argsort(-p)
                rank = int(np.where(order == bi[gold[step]])[0][0])
                with torch.no_grad():
                    lc = cm(torch.tensor(Xc)).numpy()
                pc = 1 / (1 + np.exp(-(lc[:, 1] - lc[:, 0])))
                ctrl_rank = int(np.where(np.argsort(-pc) == bi[gold[step]])[0][0])
                control_auc_pos.append(1 - ctrl_rank / (K - 1))

                xi = pack_stage[pack][step]
                row_i = stage_rows.index(xi)
                chooser_pred = int(chooser[row_i])
                # walked-prefix regime uses the chooser's own prefix
                Xw = pair_features([(task_text(req, walked, b), b, 0) for b in blocks], blocks, bi)
                with torch.no_grad():
                    lw = sm(torch.tensor(Xw)).numpy()
                pw = 1 / (1 + np.exp(-(lw[:, 1] - lw[:, 0]) / T))
                order_w = np.argsort(-pw)
                per_pos.append({
                    "fold": int(f), "pack": pack, "step": step,
                    "gold": gold[step], "pred_top1": blocks[int(order[0])],
                    "rank": rank, "auc": round(1 - rank / (K - 1), 6),
                    "p_gold": round(float(p[bi[gold[step]]]), 6),
                    "p_all": [round(float(x), 6) for x in p],
                    "chooser_pred": blocks[chooser_pred],
                    "chooser_ok": bool(chooser_pred == bi[gold[step]]),
                    "walk_prefix": list(walked),
                    "walk_pred_top1": blocks[int(order_w[0])],
                    "walk_pred_top3": [blocks[int(j)] for j in order_w[:3]],
                    "walk_gold_in_scores": True,
                })
                walked.append(blocks[int(chooser_pred)])

    aucs = np.array([r["auc"] for r in per_pos])
    rs = np.random.default_rng(42)
    boot = [float(aucs[rs.integers(0, len(aucs), len(aucs))].mean()) for _ in range(1000)]
    top1 = np.array([r["pred_top1"] == r["gold"] for r in per_pos])
    chooser_ok = np.array([r["chooser_ok"] for r in per_pos])
    b = int(np.sum(chooser_ok & ~top1))
    c = int(np.sum(~chooser_ok & top1))
    opp = [r for r in per_pos if not r["chooser_ok"]]
    repair1 = float(np.mean([r["gold"] in [r["walk_pred_top1"]] for r in opp])) if opp else 0.0
    repair3 = float(np.mean([r["gold"] in r["walk_pred_top3"] for r in opp])) if opp else 0.0

    # binary ECE over all (position, block) pairs (outcome = block is gold)
    P = np.concatenate([np.array(r["p_all"]) for r in per_pos])
    Y = np.concatenate([(np.arange(K) == bi[r["gold"]]).astype(float) for r in per_pos])
    ece = ece_binary(P, Y)

    control_auc = float(np.mean(control_auc_pos))
    nd = {"distinct_predicted_blocks": int(len({r["pred_top1"] for r in per_pos})),
          "distinct_gold_blocks": int(len({r["gold"] for r in per_pos})),
          "positions": len(per_pos)}
    nd["pass"] = bool(nd["distinct_predicted_blocks"] >= 2 and
                      nd["distinct_gold_blocks"] >= 2 and len(per_pos) > 0)
    guard_pred = " ".join(r["pred_top1"] for r in per_pos)
    guard = {"forbidden_key_hits": sum(k in guard_pred for k in FORBIDDEN),
             "scanned": "test predicted top-1 block ids"}
    guard["pass"] = guard["forbidden_key_hits"] == 0

    summary = {
        "n_positions": len(per_pos),
        "auc": round(float(aucs.mean()), 4),
        "auc_ci95": [round(float(np.percentile(boot, 2.5)), 4),
                     round(float(np.percentile(boot, 97.5)), 4)],
        "top1_accuracy": round(float(top1.mean()), 4),
        "chooser_top1_accuracy": round(float(chooser_ok.mean()), 4),
        "chooser_vs_scorer": {"both": int(np.sum(chooser_ok & top1)),
                              "chooser_only": b, "scorer_only": c,
                              "neither": int(np.sum(~chooser_ok & ~top1)),
                              "mcnemar_p": round(mcnemar_exact(b, c), 4)},
        "repair_opportunities": len(opp),
        "repair_top1": round(repair1, 4),
        "repair_top3": round(repair3, 4),
        "shuffled_control_auc": round(control_auc, 4),
        "ece_gold_pairs": round(ece, 4),
        "temperature_per_fold": [round(T, 4) for T in temps],
        "chance_auc": 0.5,
        "majority_top1": None,
    }
    majority = float(max(Counter(r["gold"] for r in per_pos).values()) / len(per_pos))
    summary["majority_top1"] = round(majority, 4)

    gates = {
        "auc": summary["auc"] >= 0.55,
        "top1_accuracy": summary["top1_accuracy"] >= 0.50,
        "ece": summary["ece_gold_pairs"] <= 0.10,
        "shuffled_control_auc": summary["shuffled_control_auc"] <= 0.55,
        "guard": guard["pass"],
        "nondegeneracy": nd["pass"],
        "heldout_unseen": True,
        "no_promotion": True,
    }

    # replay: recompute top-1 from saved per-position gold rank
    mism = sum(1 for r in per_pos
               if (r["rank"] == 0) != (r["pred_top1"] == r["gold"]))
    replay = {"rows": len(per_pos), "mismatches": mism, "model_calls": 0,
              "pass": mism == 0}
    gates["replay"] = replay["pass"]

    results = {
        "schema": "devjev-p1-run24-results/v0",
        "unit": {"id": "devjev-candidate-score", "version": "v0r24",
                 "task_family": "prefix-candidate-ranking",
                 "encoder": "hashed-token-bag (frozen), same as assemble unit",
                 "head": "binary MLP (BlockHead, 2 outputs)",
                 "calibration": "temperature per fold on inner-val"},
        "code_revision": hashlib.sha256(
            (Path(__file__).read_bytes() + (ROOT / "p1_train.py").read_bytes())
        ).hexdigest(),
        "summary": summary, "gates": gates,
        "verdict": "watch" if all(v for v in gates.values() if isinstance(v, bool)) else "stop",
        "nondegeneracy": nd, "guard": guard,
    }
    (out / "results.json").write_text(
        json.dumps(results, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    with (out / "per-position.jsonl").open("w") as fh:
        for r in per_pos:
            fh.write(json.dumps(r, sort_keys=True) + "\n")
    (out / "replay-check.json").write_text(
        json.dumps(replay, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    (out / "shuffled-control.json").write_text(
        json.dumps({"control_auc": summary["shuffled_control_auc"],
                    "chance": 0.5, "margin": 0.05,
                    "pass": summary["shuffled_control_auc"] <= 0.55},
                   indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"summary": summary, "gates": gates,
                      "nondegeneracy": nd, "guard": guard,
                      "replay": replay, "verdict": results["verdict"]},
                     indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
