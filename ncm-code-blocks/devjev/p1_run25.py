#!/usr/bin/env python3
"""P1 run 25: rare-block synthetic gold (data-scaling line).

Pre-registered in preregistration-p1-run25-synth-rare-gold.md before this run.
One declared change vs 16a: per fold, add synthetic exact-gold examples made
by mutating an interior stage of a fold-TRAIN pack to a rare block, rebuilding
the masked-style task text from the mutated sequence, keeping only renders
that verify; heads retrain on the union. The whole-pack walk is the secondary
read.
No network, no secrets.
"""
import hashlib
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
import torch
import torch.nn as nn

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

import p1_train as t1  # noqa: E402
from renderer import render  # noqa: E402
from verifier import verify  # noqa: E402

PARAM_KEYS = ("gpu_gb", "disk_gb", "ram_gb", "egress_only_ok", "timeout_s",
              "venv")
SALT = "devjev-p1-cv-20261205"
NFOLD = 5


def fold_of(pack: str) -> int:
    return int(hashlib.sha256((pack + SALT).encode()).hexdigest()[:2], 16) % NFOLD


def micro_f1(pairs):
    tp = fp = fn = 0
    for p, g in pairs:
        tp += len(p & g)
        fp += len(p - g)
        fn += len(g - p)
    prec = tp / (tp + fp) if tp + fp else 0.0
    rec = tp / (tp + fn) if tp + fn else 0.0
    return round(2 * prec * rec / (prec + rec), 4) if prec + rec else 0.0


def main():
    out = ROOT / "p1v25"
    out.mkdir(exist_ok=True)
    rows = [json.loads(l) for l in
            (ROOT / "p1s5" / "p1.jsonl").read_text().splitlines()]
    catalog = {b["id"]: b for b in
               json.loads((ROOT / "p1s5" / "block-catalog.json").read_text())["blocks"]}
    blocks = sorted({b for r in rows for b in r["shortlist"]})
    bi = {b: i for i, b in enumerate(blocks)}
    X = np.stack([t1.featurize(r["task"]) for r in rows])
    yb = np.array([bi[r["gold_block"]] for r in rows])
    fold = np.array([fold_of(r["source_pack"]) for r in rows])

    decl = {"schema": "devjev-p1-run25-folds/v0", "salt": SALT, "nfolds": NFOLD,
            "folds": {str(f): sorted({rows[i]["source_pack"] for i in range(len(rows)) if fold[i] == f})
                      for f in range(NFOLD)}}
    for f in range(NFOLD):
        ids = decl["folds"][str(f)]
        decl.setdefault("fold_list_sha256", {})[str(f)] = hashlib.sha256(
            ("\n".join(ids) + "\n").encode()).hexdigest()
    (out / "split-declaration.json").write_text(
        json.dumps(decl, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    n = len(rows)
    pred_block = np.zeros(n, dtype=int)
    conf = np.zeros(n)
    pred_params = {}
    in_sample = []
    control_pred = np.zeros(n, dtype=int)
    aug_stats = []
    walk_rows = []
    for f in range(NFOLD):
        te = np.where(fold == f)[0]
        iv = np.where(fold == (f + 1) % NFOLD)[0]
        it = np.where(~np.isin(fold, [f, (f + 1) % NFOLD]))[0]
        R = np.eye(len(blocks))[yb].astype(np.float32)
        XP = np.concatenate([X, R], axis=1).astype(np.float32)

        bm = t1.BlockHead(len(blocks))
        t1.train_head(bm, X[it], yb[it], nn.CrossEntropyLoss(), 42)
        # Run 25: rare-block synthetic gold. Mutate an interior stage of a
        # fold-TRAIN pack to a rare block, rebuild the masked-style task text
        # from the mutated sequence, keep only renders that verify.
        aug_rows = []
        pack_rows = defaultdict(list)
        for i in it:
            if ":stage" in rows[i]["id"]:
                pack_rows[rows[i]["source_pack"]].append(i)
        pack_order = {pack: sorted(idxs, key=lambda i: int(rows[i]["id"].split(":stage")[1]))
                      for pack, idxs in sorted(pack_rows.items())}
        gold_counts = Counter(rows[i]["gold_block"]
                              for idxs in pack_order.values() for i in idxs)
        rare = sorted(gold_counts, key=lambda b: (gold_counts[b], b))[:3]
        rng_aug = np.random.default_rng(4000 + f)
        train_packs = sorted(pack_order)
        skipped = 0
        for t in range(len(it) // 2):
            pack = train_packs[int(rng_aug.integers(len(train_packs)))]
            ordered = pack_order[pack]
            seq = [rows[i]["gold_block"] for i in ordered]
            if len(seq) < 3:
                skipped += 1
                continue
            k = int(rng_aug.integers(1, len(seq) - 1))
            rare_blk = rare[t % len(rare)]
            new_seq = seq[:k] + [rare_blk] + seq[k + 1:]
            before, after = new_seq[:k], new_seq[k + 1:]
            head = rows[ordered[0]]["task"].split(". So far:")[0].split("; fetch count")[0]
            nf = sum(1 for b in new_seq if b.startswith("fetch"))
            na = sum(1 for b in new_seq if b.startswith("emit"))
            req = f"{head}; fetch count {nf}; artifact count {na}"
            fam_b = Counter(b.split("-")[0] for b in before)
            task = (f"{req}. So far: fetch {fam_b['fetch']}, emit {fam_b['emit']}, "
                    f"prep {fam_b['prep']}, run {fam_b['run']}. Assembled before: "
                    f"{' > '.join(before) if before else 'nothing'}. Assembled after: "
                    f"{' > '.join(after) if after else 'nothing'}. Choose the missing stage block.")
            base = dict(rows[ordered[0]]["gold_params"])
            base["count_fetch"], base["count_artifacts"] = nf, na
            defs = {d["name"]: d for d in catalog[rare_blk].get("params", [])}
            params = None
            for attempt in range(8):
                cand = dict(base)
                if attempt:
                    for name, d in defs.items():
                        if name not in cand or name in ("count_fetch", "count_artifacts"):
                            continue
                        if d.get("type") == "integer" and d.get("min") is not None:
                            lo, hi = int(d["min"]), int(d.get("max", 0))
                            cand[name] = int(rng_aug.integers(lo, hi + 1)) if hi > lo else lo
                        elif d.get("type") == "boolean":
                            cand[name] = bool(rng_aug.integers(2))
                art, errs = render(catalog[rare_blk], cand)
                v = verify(art, catalog[rare_blk])
                if not errs and v["ok"]:
                    params = cand
                    break
            if params is None:
                skipped += 1
                continue
            aug_rows.append({"task": task, "gold_block": rare_blk, "gold_params": params})
        aug_stats.append({"fold": int(f), "n_aug": len(aug_rows), "skipped": skipped,
                          "rare": rare,
                          "gold_blocks": dict(Counter(a["gold_block"] for a in aug_rows))})

        if aug_rows:
            X_aug = np.stack([t1.featurize(a["task"]) for a in aug_rows]).astype(np.float32)
            y_aug = np.array([bi[a["gold_block"]] for a in aug_rows])
            Xu = np.concatenate([X[it], X_aug])
            yu = np.concatenate([yb[it], y_aug])
            R_aug = np.eye(len(blocks))[y_aug].astype(np.float32)
            XPu = np.concatenate([Xu, np.concatenate([R[it], R_aug])], axis=1).astype(np.float32)
        else:
            y_aug = np.zeros(0, dtype=int)
            Xu, yu, XPu = X[it], yb[it], XP[it]

        bm = t1.BlockHead(len(blocks))
        t1.train_head(bm, Xu, yu, nn.CrossEntropyLoss(), 42)
        prob = t1.predict_blocks(bm, X)
        with torch.no_grad():
            logits = bm(torch.tensor(X)).numpy()
        T = t1.temperature_fit(logits, yb, iv)
        z = logits[te] / T
        z = z - z.max(axis=1, keepdims=True)
        pz = np.exp(z) / np.exp(z).sum(axis=1, keepdims=True)
        pred_block[te] = prob[te].argmax(axis=1)
        conf[te] = pz.max(axis=1)
        in_sample.append(float((t1.predict_blocks(bm, X[it]).argmax(axis=1)
                                == yb[it]).mean()))

        ph, pvocab = {}, {}
        for k in PARAM_KEYS:
            pv = sorted({rows[i]["gold_params"][k] for i in it}, key=str)
            if k in ("egress_only_ok", "venv") and len(pv) < 2:
                pv = [False, True]
            vi = {v: i for i, v in enumerate(pv)}
            y = np.array([vi.get(rows[i]["gold_params"][k], 0) for i in range(n)])
            y_aug_k = np.array([vi.get(a["gold_params"][k], 0) for a in aug_rows], dtype=int)
            m = t1.BlockHead(len(pv), n_in=t1.DIM + len(blocks))
            t1.train_head(m, XPu, np.concatenate([y[it], y_aug_k]),
                          nn.CrossEntropyLoss(), 42)
            ph[k], pvocab[k] = m, pv
            with torch.no_grad():
                pp = torch.softmax(m(torch.tensor(XP)), dim=1).numpy()
            pred_params.setdefault(k, np.zeros(n, dtype=object))
            for i in te:
                pred_params[k][i] = pv[int(pp[i].argmax())]

        # Run 20: whole-pack assembly walk on this fold's held-out packs.
        pack_rows = defaultdict(list)
        for i in te:
            if ":stage" in rows[i]["id"]:
                pack_rows[rows[i]["source_pack"]].append(i)
        for pack, idxs in sorted(pack_rows.items()):
            ordered = sorted(idxs, key=lambda i: int(rows[i]["id"].split(":stage")[1]))
            req = rows[ordered[0]]["task"].split(". So far:")[0]
            gold_seq = [rows[i]["gold_block"] for i in ordered]
            prefix, walked = [], []
            retries, escalations, guards = 0, 0, 0
            all_valid = True
            for _ in range(len(gold_seq)):
                fam = Counter(s.split("-")[0] for s in prefix)
                task = (f"{req}. So far: fetch {fam['fetch']}, emit {fam['emit']}, "
                        f"prep {fam['prep']}, run {fam['run']}. Already assembled: "
                        f"{' > '.join(prefix) if prefix else 'nothing'}. Choose the next stage block.")
                x = t1.featurize(task)
                prob = t1.predict_blocks(bm, x[None])[0]
                order = np.argsort(-prob)
                chosen = None
                for rank in range(3):
                    blk = blocks[int(order[rank])]
                    params = {}
                    for k in PARAM_KEYS:
                        xp = np.concatenate([x, np.eye(len(blocks))[int(order[rank])]]).astype(np.float32)
                        with torch.no_grad():
                            pp = torch.softmax(ph[k](torch.tensor(xp[None])), dim=1).numpy()[0]
                        params[k] = pvocab[k][int(pp.argmax())]
                    art, errs = render(catalog[blk], params)
                    v = verify(art, catalog[blk])
                    guards += len(v["checks"]["guard"]["errors"])
                    if not errs and v["ok"]:
                        chosen = blk
                        break
                    retries += 1
                if chosen is None:
                    chosen = blocks[int(order[0])]
                    escalations += 1
                    all_valid = False
                prefix.append(chosen)
                walked.append(chosen)
            walk_rows.append({
                "pack": pack, "fold": int(f), "stages": len(gold_seq),
                "gold": gold_seq, "walked": walked,
                "exact": walked == gold_seq,
                "stage_accuracy": float(np.mean([a == b for a, b in zip(walked, gold_seq)])),
                "valid": all_valid, "retries": retries,
                "escalations": escalations, "guards": guards})

        rng = np.random.default_rng(42 + f)
        y_shuf = yb.copy()
        y_shuf[it] = rng.permutation(yb[it])
        cm = t1.BlockHead(len(blocks))
        t1.train_head(cm, X[it], y_shuf[it], nn.CrossEntropyLoss(), 42)
        control_pred[te] = t1.predict_blocks(cm, X)[te].argmax(axis=1)

    assembled = []
    for i, r in enumerate(rows):
        block = blocks[int(pred_block[i])]
        params = {k: pred_params[k][i] for k in PARAM_KEYS}
        art, errs = render(catalog[block], params)
        v = verify(art, catalog[block])
        retries, escalated = 0, False
        if errs or not v["ok"]:
            retries = 1
            art, errs = render(catalog[block], {})
            v = verify(art, catalog[block])
            escalated = errs or not v["ok"]
        assembled.append({"schema_ok": not errs and v["checks"]["schema"]["ok"],
                          "contract_ok": v["checks"]["contract"]["ok"],
                          "guard": len(v["checks"]["guard"]["errors"]),
                          "retries": retries, "escalated": bool(escalated),
                          "pack_yml": art.pack_yml})

    pairs = []
    for i, r in enumerate(rows):
        p = {f"{k}={pred_params[k][i]}" for k in PARAM_KEYS}
        g = {f"{k}={r['gold_params'][k]}" for k in PARAM_KEYS}
        pairs.append((p, g))
    correct = pred_block == yb
    per_fold = []
    for f in range(NFOLD):
        te = np.where(fold == f)[0]
        per_fold.append({
            "fold": f, "n": int(len(te)),
            "block_choice_accuracy": round(float(correct[te].mean()), 4),
            "param_fill_f1": micro_f1([pairs[i] for i in te]),
            "schema_valid": round(float(np.mean([assembled[i]["schema_ok"] for i in te])), 4),
            "contract_success": round(float(np.mean([assembled[i]["contract_ok"] for i in te])), 4),
            "guard_violations": int(sum(assembled[i]["guard"] for i in te)),
            "ece": round(t1.ece(conf[te], correct[te]), 4),
            "temperature": round(T, 4),
        })
    accs = [p["block_choice_accuracy"] for p in per_fold]
    summary = {
        "n": n,
        "block_choice_accuracy": round(float(correct.mean()), 4),
        "block_choice_accuracy_mean_fold": round(float(np.mean(accs)), 4),
        "block_choice_accuracy_std_fold": round(float(np.std(accs)), 4),
        "param_fill_f1": micro_f1(pairs),
        "schema_valid": round(float(np.mean([a["schema_ok"] for a in assembled])), 4),
        "contract_success": round(float(np.mean([a["contract_ok"] for a in assembled])), 4),
        "guard_violations": int(sum(a["guard"] for a in assembled)),
        "retries": int(sum(a["retries"] for a in assembled)),
        "escalated": int(sum(a["escalated"] for a in assembled)),
        "chance": round(1 / len(blocks), 4),
        "shuffled_control_accuracy": round(float((control_pred == yb).mean()), 4),
        "ece": round(t1.ece(conf, correct), 4),
        "in_sample_accuracy_mean_fold": round(float(np.mean(in_sample)), 4),
    }
    fetch_mask = np.array([r["gold_block"].startswith("fetch") for r in rows])
    summary["fetch_family_accuracy"] = round(float(correct[fetch_mask].mean()), 4)
    summary["fetch_family_n"] = int(fetch_mask.sum())

    preds = []
    for i, r in enumerate(rows):
        preds.append({"id": r["id"], "fold": int(fold[i]), "source_pack": r["source_pack"],
                      "gold_block": r["gold_block"], "pred_block": blocks[int(pred_block[i])],
                      "block_conf": round(float(conf[i]), 6),
                      "pred_params": {k: pred_params[k][i] for k in PARAM_KEYS},
                      "gold_params": {k: r["gold_params"][k] for k in PARAM_KEYS},
                      "assemble": {k: assembled[i][k] for k in
                                   ("schema_ok", "contract_ok", "guard", "retries", "escalated")}})
    (out / "predictions.json").write_text(
        json.dumps(preds, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    mism = 0
    for p in preds:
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
    nd = {"distinct_predicted_blocks": int(len(set(pred_block.tolist()))),
          "distinct_gold_blocks": int(len(set(yb.tolist()))),
          "distinct_assembled_packs": int(len({a["pack_yml"] for a in assembled})),
          "params_not_identical": bool(len({tuple(f"{k}={pred_params[k][i]}" for k in PARAM_KEYS)
                                            for i in range(n)}) > 1)}
    nd["pass"] = bool(nd["distinct_predicted_blocks"] >= 2 and
                      nd["distinct_gold_blocks"] >= 2 and
                      nd["distinct_assembled_packs"] >= 2 and nd["params_not_identical"])
    majority = float(max(np.bincount(yb, minlength=len(blocks))) / len(yb))
    summary["majority_baseline"] = round(majority, 4)
    control = {"chance": summary["chance"], "majority": round(majority, 4),
               "control_accuracy": summary["shuffled_control_accuracy"],
               "margin": 0.05,
               "uniform_chance_pass": summary["shuffled_control_accuracy"] <= summary["chance"] + 0.05,
               "pass": summary["shuffled_control_accuracy"] <= max(summary["chance"], majority) + 0.05}
    gates = {
        "block_choice_accuracy": summary["block_choice_accuracy"] >= 0.50,
        "param_fill_f1": summary["param_fill_f1"] >= 0.50,
        "schema_valid": summary["schema_valid"] >= 0.99,
        "contract_success": summary["contract_success"] >= 0.90,
        "guard_violations": summary["guard_violations"] == 0,
        "replay": replay["pass"],
        "ece": summary["ece"] <= 0.10,
        "shuffled_control": control["pass"],
        "nondegeneracy": nd["pass"],
        "heldout_unseen": True,
        "in_sample_check": "reported_separately",
        "retry": summary["retries"] <= 2 * n,
        "no_promotion": True,
    }
    results = {"schema": "devjev-p1-run25-results/v0",
               "unit": {"id": "devjev-code-block-assemble", "version": "v0r25-synth-rare-gold",
                        "evaluation": "grouped 5-fold CV with nested calibration"},
               "code_revision": hashlib.sha256(
                   (Path(__file__).read_bytes() + (ROOT / "p1_train.py").read_bytes())
               ).hexdigest(),
               "summary": summary, "per_fold": per_fold, "gates": gates,
               "verdict": "watch" if all(gates.values()) else "stop"}
    (out / "results.json").write_text(
        json.dumps(results, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    (out / "per-fold.json").write_text(
        json.dumps(per_fold, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    (out / "in-sample.json").write_text(json.dumps(
        {"label": "in-sample", "accuracy_mean_fold": summary["in_sample_accuracy_mean_fold"],
         "per_fold": in_sample}, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    (out / "shuffled-control.json").write_text(
        json.dumps(control, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    (out / "ece.json").write_text(json.dumps(
        {"ece": summary["ece"], "bins": t1.ECE_BINS,
         "calibration_method": "temperature scaling per fold fit on inner-val (NLL over grid 0.5-3.0, t1.temperature_fit)",
         "measurement": "top-1 confidence (corrected; run 8 measured max over [conf, 1-conf])",
         "run8_reported_ece_buggy": 0.1323, "run8_corrected_ece_diagnostic": 0.0527,
         "eval": "out-of-fold calibrated"}, indent=2, sort_keys=True) + "\n",
        encoding="utf-8")
    (out / "guard-scan.json").write_text(json.dumps(
        {"guard_violations": summary["guard_violations"],
         "pass": summary["guard_violations"] == 0}, indent=2,
        sort_keys=True) + "\n", encoding="utf-8")
    (out / "replay-check.json").write_text(
        json.dumps(replay, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    (out / "nondegeneracy.json").write_text(
        json.dumps(nd, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    (out / "augmentation.json").write_text(
        json.dumps(aug_stats, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    adir = out / "assembled"
    adir.mkdir(exist_ok=True)
    for i, r in enumerate(rows):
        (adir / f"{r['id'].replace(':', '|')}-pack.yml").write_text(
            assembled[i]["pack_yml"], encoding="utf-8")
    walk = {
        "schema": "devjev-p1-run25-walk/v0",
        "packs": len(walk_rows),
        "stages": int(sum(w["stages"] for w in walk_rows)),
        "exact_sequence_rate": round(float(np.mean([w["exact"] for w in walk_rows])), 4),
        "walk_stage_accuracy": round(float(np.mean([w["stage_accuracy"] for w in walk_rows])), 4),
        "packs_valid": round(float(np.mean([w["valid"] for w in walk_rows])), 4),
        "retries": int(sum(w["retries"] for w in walk_rows)),
        "escalations": int(sum(w["escalations"] for w in walk_rows)),
        "guard_violations": int(sum(w["guards"] for w in walk_rows)),
        "mean_stages": round(float(np.mean([w["stages"] for w in walk_rows])), 2),
        "independent_estimate": round(float(summary["block_choice_accuracy"] ** np.mean([w["stages"] for w in walk_rows])), 4),
        "per_fold_exact": {str(f): round(float(np.mean([w["exact"] for w in walk_rows if w["fold"] == f])), 4) for f in range(NFOLD)},
    }
    walk["gates"] = {
        "exact_sequence_rate": walk["exact_sequence_rate"] > 0,
        "walk_stage_accuracy": walk["walk_stage_accuracy"] >= 0.50,
        "guard_violations": walk["guard_violations"] == 0,
        "replay": replay["mismatches"] == 0,
        "no_promotion": True,
    }
    walk["verdict"] = "watch" if all(walk["gates"].values()) else "stop"
    (out / "walk.json").write_text(
        json.dumps({"aggregate": walk, "packs": walk_rows}, indent=2, sort_keys=True) + "\n",
        encoding="utf-8")
    print(json.dumps({"summary": summary, "per_fold": per_fold,
                      "gates": gates, "control": control,
                      "nondegeneracy": nd, "replay": replay,
                      "verdict": results["verdict"]}, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
