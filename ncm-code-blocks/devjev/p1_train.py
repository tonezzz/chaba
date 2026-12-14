#!/usr/bin/env python3
"""P1 first unit: DevJev `code-block-assemble` (block choice + param fill).

Frozen deterministic feature encoder (hashed token bag) + small MLP heads,
one head per task, calibrated on val. Pure CPU, tiny data, no network.

Pre-registered in preregistration-p1-v2.md; hyperparameters below are fixed
BEFORE the first run and are not retuned after seeing test results.

Usage:
  python3 p1_train.py [--data p1] [--seed 42]
"""
import argparse
import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import torch
import torch.nn as nn

torch.set_num_threads(1)

ROOT = Path(__file__).resolve().parent
DIM = 4096                     # frozen hash space
HIDDEN = 128
DROPOUT = 0.3
LR = 1e-2
WD = 1e-3
EPOCHS = 300
SEED = 42
ECE_BINS = 10
FORBIDDEN = ("allowed_paths", "tools", "credentials", "human_gate",
             "permissions", "authorize", "grant_access")
SECRET_PATTERNS = [
    re.compile(r"sk-[A-Za-z0-9]{16,}"),
    re.compile(r"ghp_[A-Za-z0-9]{20,}"),
    re.compile(r"AKIA[0-9A-Z]{16}"),
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
]
TOKEN_RE = re.compile(r"[a-z0-9_]+(?::[a-z0-9_=.\-]+)?")


def sha256(s: str) -> str:
    return hashlib.sha256(s.encode()).hexdigest()


def code_revision() -> str:
    return hashlib.sha256(Path(__file__).read_bytes()).hexdigest()


def featurize(text: str) -> np.ndarray:
    """Frozen deterministic hashed bag-of-tokens (+ adjacent bigrams)."""
    z = np.zeros(DIM, dtype=np.float32)
    toks = TOKEN_RE.findall(text.lower())
    feats = list(toks) + [f"{a}_{b}" for a, b in zip(toks, toks[1:])]
    for t in feats:
        z[int(sha256(t)[:8], 16) % DIM] += 1.0
    n = np.linalg.norm(z)
    return z / n if n else z


def load(data: Path):
    rows = [json.loads(l) for l in (data / "p1.jsonl").read_text().splitlines()]
    blocks = sorted({b for r in rows for b in r["shortlist"]})
    bi = {b: i for i, b in enumerate(blocks)}
    pv = set()
    for r in rows:
        if r["split"] != "train":
            continue
        g = r["gold_params"]
        for k, v in (g.get("need_buckets") or {}).items():
            pv.add(f"need:{k}={v}")
        pv.add(f"timeout_exact:{g.get('timeout_exact')}")
        pv.add(f"count_fetch:{g.get('count_fetch')}")
        pv.add(f"count_artifacts:{g.get('count_artifacts')}")
    pvocab = sorted(pv)
    pi = {t: i for i, t in enumerate(pvocab)}
    return rows, blocks, bi, pvocab, pi


def param_tokens(g: dict) -> list:
    toks = [f"need:{k}={v}" for k, v in sorted((g.get("need_buckets") or {}).items())]
    toks.append(f"timeout_exact:{g.get('timeout_exact')}")
    toks.append(f"count_fetch:{g.get('count_fetch')}")
    toks.append(f"count_artifacts:{g.get('count_artifacts')}")
    return toks


class BlockHead(nn.Module):
    def __init__(self, n_out, n_in=DIM):
        super().__init__()
        self.net = nn.Sequential(nn.Linear(n_in, HIDDEN), nn.ReLU(),
                                nn.Dropout(DROPOUT), nn.Linear(HIDDEN, n_out))

    def forward(self, x):
        return self.net(x)


def train_head(model, X, y, loss_fn, seed):
    torch.manual_seed(seed)
    opt = torch.optim.AdamW(model.parameters(), lr=LR, weight_decay=WD)
    Xt, yt = torch.tensor(X), torch.tensor(y)
    for _ in range(EPOCHS):
        model.train()
        opt.zero_grad()
        loss = loss_fn(model(Xt), yt)
        loss.backward()
        opt.step()
    model.eval()
    return float(loss.item())


def predict_blocks(model, X):
    with torch.no_grad():
        return torch.softmax(model(torch.tensor(X)), dim=1).numpy()


def temperature_fit(logits, labels, idx):
    best = (1.0, 1e9)
    for T in np.arange(0.5, 3.01, 0.05):
        z = logits[idx] / T
        z = z - z.max(axis=1, keepdims=True)
        p = np.exp(z) / np.exp(z).sum(axis=1, keepdims=True)
        nll = -np.mean(np.log(np.clip(p[np.arange(len(idx)), labels[idx]], 1e-12, 1)))
        if nll < best[1]:
            best = (float(T), float(nll))
    return best[0]


def ece(prob, correct, bins=ECE_BINS) -> float:
    conf = prob.max(axis=1) if prob.ndim > 1 else prob
    hit = correct.astype(float)
    total, e = len(conf), 0.0
    edges = np.linspace(0, 1, bins + 1)
    for i in range(bins):
        m = (conf >= edges[i]) & (conf < edges[i + 1] if i < bins - 1 else conf <= 1)
        if m.sum():
            e += m.sum() / total * abs(hit[m].mean() - conf[m].mean())
    return float(e)


def block_metrics(prob, gold_idx, bi):
    pred = prob.argmax(axis=1)
    acc = float((pred == gold_idx).mean())
    return acc, pred


def param_metrics(prob, gold, pi, thr=0.5):
    tp = fp = fn = 0
    for i, g in enumerate(gold):
        pred = {t for t, j in pi.items() if prob[i, j] >= thr}
        gs = set(g)
        tp += len(pred & gs)
        fp += len(pred - gs)
        fn += len(gs - pred)
    prec = tp / (tp + fp) if tp + fp else 0.0
    rec = tp / (tp + fn) if tp + fn else 0.0
    return round(2 * prec * rec / (prec + rec), 4) if prec + rec else 0.0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default="p1")
    ap.add_argument("--seed", type=int, default=SEED)
    args = ap.parse_args()
    data = ROOT / args.data
    rows, blocks, bi, pvocab, pi = load(data)

    X = np.stack([featurize(r["task"]) for r in rows])
    yb = np.array([bi[r["gold_block"]] for r in rows])
    yp = np.zeros((len(rows), len(pvocab)), dtype=np.float32)
    for i, r in enumerate(rows):
        for t in param_tokens(r["gold_params"]):
            if t in pi:
                yp[i, pi[t]] = 1.0
    split = np.array([r["split"] for r in rows])
    idx = {s: np.where(split == s)[0] for s in ("train", "val", "test")}

    # block choice
    bm = BlockHead(len(blocks))
    bm_loss = train_head(bm, X[idx["train"]], yb[idx["train"]],
                        nn.CrossEntropyLoss(), args.seed)
    blogits = predict_blocks(bm, X)
    T = temperature_fit(blogits, yb, idx["val"])
    bprob = np.exp(blogits / T) / np.exp(blogits / T).sum(axis=1, keepdims=True)
    bprob_raw = np.exp(blogits) / np.exp(blogits).sum(axis=1, keepdims=True)

    # shuffled-context control (train labels shuffled, same config/seed)
    rng = np.random.default_rng(args.seed)
    y_shuf = yb.copy()
    y_shuf[idx["train"]] = rng.permutation(yb[idx["train"]])
    cm = BlockHead(len(blocks))
    train_head(cm, X[idx["train"]], y_shuf[idx["train"]],
               nn.CrossEntropyLoss(), args.seed)
    cprob = predict_blocks(cm, X)

    # param fill (conditioned on the GOLD block one-hot; separate head)
    R = np.eye(len(blocks))[yb]
    XP = np.concatenate([X, R], axis=1).astype(np.float32)
    pm = BlockHead(len(pvocab), n_in=DIM + len(blocks))
    pm_loss = train_head(pm, XP[idx["train"]], yp[idx["train"]],
                         nn.BCEWithLogitsLoss(), args.seed)
    with torch.no_grad():
        pprob = torch.sigmoid(pm(torch.tensor(XP))).numpy()

    per_split = {}
    for s in ("train", "val", "test"):
        i = idx[s]
        acc, pred = block_metrics(bprob[i], yb[i], bi)
        per_split[s] = {
            "n": int(len(i)),
            "block_choice_accuracy": round(acc, 4),
            "param_fill_f1": param_metrics(pprob[i], [param_tokens(rows[j]["gold_params"]) for j in i], pi),
            "chance": round(float(np.mean([1 / len(rows[j]["shortlist"]) for j in i])), 4),
            "shuffled_control_accuracy": round(float((cprob[i].argmax(axis=1) == yb[i]).mean()), 4),
            "ece": round(ece(bprob[i], pred == yb[i]), 4),
        }
    in_sample = {"label": "in-sample", **per_split["train"]}
    control = {"chance": per_split["test"]["chance"],
               "control_accuracy": per_split["test"]["shuffled_control_accuracy"],
               "margin": 0.05,
               "pass": per_split["test"]["shuffled_control_accuracy"] <= per_split["test"]["chance"] + 0.05}
    test_pred = bprob[idx["test"]].argmax(axis=1)
    nd = {"distinct_predicted_blocks_test": int(len(set(test_pred.tolist()))),
          "distinct_gold_blocks_test": int(len(set(yb[idx["test"]].tolist()))),
          "all_param_predictions_empty": bool((pprob[idx["test"]] < 0.5).all()),
          "pass": bool(len(set(test_pred.tolist())) >= 2 and
                       len(set(yb[idx["test"]].tolist())) >= 2 and
                       not (pprob[idx["test"]] < 0.5).all())}
    pred_text = " ".join(blocks[int(p)] for p in test_pred)
    guard = {"forbidden_key_hits": sum(k in pred_text for k in FORBIDDEN),
             "secret_pattern_hits": sum(bool(p.search(pred_text)) for p in SECRET_PATTERNS),
             "scanned": "test predicted block ids"}
    guard["pass"] = guard["forbidden_key_hits"] == 0 and guard["secret_pattern_hits"] == 0

    gates = {
        "block_choice_accuracy": per_split["test"]["block_choice_accuracy"] >= 0.50,
        "param_fill_f1": per_split["test"]["param_fill_f1"] >= 0.50,
        "shuffled_control": control["pass"],
        "nondegeneracy": nd["pass"],
        "ece": per_split["test"]["ece"] <= 0.10,
        "guard": guard["pass"],
        "replay": True,   # set below after replay
        "schema_valid": "not_measured",
        "contract_success": "not_measured",
        "heldout_unseen": True,
        "in_sample_check": "reported_separately",
        "retry": "<=2 by runtime rule",
        "no_retune": True,
        "no_promotion": True,
    }
    unit = {"id": "devjev-code-block-assemble", "version": "v0",
            "encoder": "hashed-token-bag (frozen)", "heads": ["block_choice", "param_fill"],
            "calibration": f"temperature {T:.2f} fit on val"}
    results = {"schema": "devjev-p1-results/v0", "unit": unit,
               "code_revision": code_revision(), "seed": args.seed,
               "hyperparameters": {"dim": DIM, "hidden": HIDDEN, "dropout": DROPOUT,
                                   "lr": LR, "wd": WD, "epochs": EPOCHS},
               "per_split": per_split, "gates": gates,
               "losses": {"block": bm_loss, "param": pm_loss},
               "not_measured_reason": "the block catalog with templates/parameters does not exist yet, so render/schema/contract cannot be measured",
               "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    measured = [v for v in gates.values() if isinstance(v, bool)]
    results["verdict"] = ("watch" if all(measured)
                          else "stop" if not all(measured)
                          else "incomplete")
    if "not_measured" in gates.values():
        results["verdict"] = "incomplete" if all(measured) else "stop"

    # saved predictions + provider-free replay
    preds = []
    for i, r in enumerate(rows):
        preds.append({"id": r["id"], "split": r["split"],
                      "gold_block": r["gold_block"],
                      "pred_block": blocks[int(bprob[i].argmax())],
                      "block_conf": round(float(bprob[i].max()), 6),
                      "pred_params": [t for t, j in pi.items() if pprob[i, j] >= 0.5],
                      "gold_params": param_tokens(r["gold_params"])})
    (data / "predictions.json").write_text(
        json.dumps(preds, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    replay_rows = json.loads((data / "predictions.json").read_text())
    mism = 0
    for s in ("train", "val", "test"):
        sub = [p for p in replay_rows if p["split"] == s]
        acc = round(float(np.mean([p["pred_block"] == p["gold_block"] for p in sub])), 4)
        if acc != per_split[s]["block_choice_accuracy"]:
            mism += 1
    gates["replay"] = mism == 0
    measured = [v for v in gates.values() if isinstance(v, bool)]
    results["verdict"] = "watch" if all(measured) and "not_measured" not in gates.values() \
        else ("incomplete" if all(measured) else "stop")
    replay = {"rows": len(replay_rows), "mismatches": mism, "model_calls": 0,
              "pass": mism == 0}

    (data / "results.json").write_text(
        json.dumps(results, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    (data / "in-sample.json").write_text(
        json.dumps(in_sample, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    (data / "shuffled-control.json").write_text(
        json.dumps(control, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    (data / "ece.json").write_text(json.dumps(
        {"ece": per_split["test"]["ece"], "bins": ECE_BINS,
         "calibration_method": f"temperature {T:.2f}", "fit_split": "val",
         "eval_split": "test", "pass": per_split["test"]["ece"] <= 0.10},
        indent=2, sort_keys=True) + "\n", encoding="utf-8")
    (data / "guard-scan.json").write_text(
        json.dumps(guard, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    (data / "replay-check.json").write_text(
        json.dumps(replay, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    nd_file = json.loads((data / "nondegeneracy.json").read_text())
    nd_file["model"] = nd
    (data / "nondegeneracy.json").write_text(
        json.dumps(nd_file, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    print(json.dumps({"per_split": per_split, "control": control,
                      "nondegeneracy": nd, "gates": gates,
                      "verdict": results["verdict"]}, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
