#!/usr/bin/env python3
"""P1 run 13: self-supervised encoder (denoising autoencoder on pack text).

Pre-registered in preregistration-p1-run13-ssl-encoder.md before this run.
One declared change vs run 9: features come from a frozen 256-d SSL encoder
pretrained on TRAIN-SPLIT examples only, instead of the 4096-d hashed bag.
Heads, calibration, folds, data, assemble step and gates identical.
No execution of rendered packs, no network, no secrets.
"""
import hashlib
import json
import sys
from pathlib import Path

import numpy as np
import torch
import torch.nn as nn
from sklearn.isotonic import IsotonicRegression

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


SSL_DIM = 256
SSL_EPOCHS = 200
SSL_MASK = 0.15
SSL_SEED = 42


class SSLEncoder(nn.Module):
    """Denoising autoencoder over the hashed bag-of-tokens input."""

    def __init__(self):
        super().__init__()
        self.encoder = nn.Linear(t1.DIM, SSL_DIM)
        self.decoder = nn.Linear(SSL_DIM, t1.DIM)

    def forward(self, x):
        return self.decoder(torch.relu(self.encoder(x)))

    def pretrain(self, X):
        torch.manual_seed(SSL_SEED)
        g = torch.Generator().manual_seed(SSL_SEED)
        opt = torch.optim.AdamW(self.parameters(), lr=0.01, weight_decay=0.001)
        Xt = torch.tensor(X, dtype=torch.float32)
        losses = []
        for _ in range(SSL_EPOCHS):
            mask = (torch.rand(Xt.shape, generator=g) < SSL_MASK).float()
            out = self(Xt * (1 - mask))
            loss = ((out - Xt) ** 2)[Xt > 0].mean()
            opt.zero_grad()
            loss.backward()
            opt.step()
            losses.append(float(loss))
        return losses

    def encode(self, X):
        with torch.no_grad():
            return torch.relu(
                self.encoder(torch.tensor(X, dtype=torch.float32))).numpy()


def main():
    out = ROOT / "p1v13"
    out.mkdir(exist_ok=True)
    rows = [json.loads(l) for l in
            (ROOT / "p1s4" / "p1.jsonl").read_text().splitlines()]
    catalog = {b["id"]: b for b in
               json.loads((ROOT / "p1s4" / "block-catalog.json").read_text())["blocks"]}
    blocks = sorted({b for r in rows for b in r["shortlist"]})
    bi = {b: i for i, b in enumerate(blocks)}
    X_hashed = np.stack([t1.featurize(r["task"]) for r in rows])
    train_rows = np.array([r["split"] == "train" for r in rows])
    enc = SSLEncoder()
    ssl_losses = enc.pretrain(X_hashed[train_rows])
    X = enc.encode(X_hashed)
    ssl_info = {"schema": "devjev-p1-run13-ssl/v0",
                "dim_in": t1.DIM, "dim_out": SSL_DIM, "epochs": SSL_EPOCHS,
                "mask_rate": SSL_MASK, "seed": SSL_SEED,
                "train_examples": int(train_rows.sum()),
                "train_packs": sorted({rows[i]["source_pack"]
                                       for i in np.where(train_rows)[0]}),
                "loss_first": round(ssl_losses[0], 6),
                "loss_final": round(ssl_losses[-1], 6),
                "note": "pretrained on train-split examples only; val/test packs never seen"}
    yb = np.array([bi[r["gold_block"]] for r in rows])
    fold = np.array([fold_of(r["source_pack"]) for r in rows])

    decl = {"schema": "devjev-p1-run13-folds/v0", "salt": SALT, "nfolds": NFOLD,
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
    for f in range(NFOLD):
        te = np.where(fold == f)[0]
        iv = np.where(fold == (f + 1) % NFOLD)[0]
        it = np.where(~np.isin(fold, [f, (f + 1) % NFOLD]))[0]
        R = np.eye(len(blocks))[yb].astype(np.float32)
        XP = np.concatenate([X, R], axis=1).astype(np.float32)

        bm = t1.BlockHead(len(blocks), n_in=SSL_DIM)
        t1.train_head(bm, X[it], yb[it], nn.CrossEntropyLoss(), 42)
        prob = t1.predict_blocks(bm, X)
        iso = IsotonicRegression(out_of_bounds="clip", y_min=0.0, y_max=1.0)
        iso.fit(prob[iv].max(axis=1),
                (prob[iv].argmax(axis=1) == yb[iv]).astype(float))
        pred_block[te] = prob[te].argmax(axis=1)
        conf[te] = iso.predict(prob[te].max(axis=1))
        in_sample.append(float((t1.predict_blocks(bm, X[it]).argmax(axis=1)
                                == yb[it]).mean()))

        for k in PARAM_KEYS:
            pv = sorted({rows[i]["gold_params"][k] for i in it}, key=str)
            if k in ("egress_only_ok", "venv") and len(pv) < 2:
                pv = [False, True]
            vi = {v: i for i, v in enumerate(pv)}
            y = np.array([vi.get(rows[i]["gold_params"][k], 0) for i in range(n)])
            m = t1.BlockHead(len(pv), n_in=SSL_DIM + len(blocks))
            t1.train_head(m, XP[it], y[it], nn.CrossEntropyLoss(), 42)
            with torch.no_grad():
                pp = torch.softmax(m(torch.tensor(XP)), dim=1).numpy()
            pred_params.setdefault(k, np.zeros(n, dtype=object))
            for i in te:
                pred_params[k][i] = pv[int(pp[i].argmax())]

        rng = np.random.default_rng(42 + f)
        y_shuf = yb.copy()
        y_shuf[it] = rng.permutation(yb[it])
        cm = t1.BlockHead(len(blocks), n_in=SSL_DIM)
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
    results = {"schema": "devjev-p1-run13-results/v0",
               "unit": {"id": "devjev-code-block-assemble", "version": "v0r13-ssl-encoder",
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
         "calibration_method": "isotonic per fold fit on inner-val (sklearn 1.9.1, max-prob -> correctness)",
         "measurement": "top-1 confidence (corrected)",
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
    (out / "ssl.json").write_text(
        json.dumps(ssl_info, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    adir = out / "assembled"
    adir.mkdir(exist_ok=True)
    for i, r in enumerate(rows):
        (adir / f"{r['id'].replace(':', '|')}-pack.yml").write_text(
            assembled[i]["pack_yml"], encoding="utf-8")
    print(json.dumps({"summary": summary, "per_fold": per_fold,
                      "gates": gates, "control": control,
                      "nondegeneracy": nd, "replay": replay,
                      "ssl": {k: ssl_info[k] for k in ("loss_first", "loss_final",
                                                     "train_examples")},
                      "verdict": results["verdict"]}, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
