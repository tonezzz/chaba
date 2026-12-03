#!/usr/bin/env python3
"""Supervised block-identity conditioning — a different approach after VQ collapse.

Level-parallel detail generator: given ONLY the block role (Jev/nest choice),
predict all 81 detail tokens in ONE forward pass. No VQ tokenizer, no nested
dropout, no padding-based metric. Gates declared BEFORE training.
"""
import json
import os
import time
from pathlib import Path

os.environ["ATEN_CPU_CAPABILITY"] = "default"
os.environ["MKL_ENABLE_INSTRUCTIONS"] = "AVX2"

import torch
import torch.nn as nn

ROOT = Path(__file__).resolve().parent
PACKET = ROOT / "packet-rolecond"
PACKET.mkdir(parents=True, exist_ok=True)
GATES = {"pad_excluded_f1_min": 0.50, "produce_rate_min": 0.05}
PRE = {"experiment": "ncm-role-conditioned-detail-generator",
       "card": "OPS-1325", "status": "declared before training",
       "gates": GATES,
       "rationale": "VQ tokenizer collapsed on both Sudoku and pack; "
                    "condition the level-parallel generator directly on the "
                    "block role chosen by Jev/nest (Variant B premise)",
       "paid_spend_usd": 0.0}
(PACKET / "pre-registration.json").write_text(
    json.dumps(PRE, indent=2, sort_keys=True) + "\n", encoding="utf-8")

V = 81          # detail tokens (ids 0..80); 127 = PAD
SEQ = 64
NROLE = 24
BATCH = 128
EPOCHS = 40
CORRUPT = 0.30


def bits(ids):
    x = torch.zeros(ids.shape[0], V)
    for j in range(V):
        x[:, j] = (ids == j).any(dim=1).float()
    return x


def main():
    train = torch.load(ROOT / "data-pack/pack_cond_train.pt", weights_only=False)
    held = torch.load(ROOT / "data-pack/pack_cond_heldout.pt", weights_only=False)
    xt, rt = bits(train["ids"]), train["roles"]
    xh, rh = bits(held["ids"]), held["roles"]
    torch.manual_seed(42)
    model = nn.Sequential(
        nn.Linear(NROLE + V, 256), nn.ReLU(),
        nn.Linear(256, 256), nn.ReLU(),
        nn.Linear(256, V))
    opt = torch.optim.Adam(model.parameters(), lr=1e-3)
    lossf = nn.BCEWithLogitsLoss()
    t0 = time.time()
    model.train()
    for ep in range(EPOCHS):
        perm = torch.randperm(len(xt))
        total = 0.0
        for i in range(0, len(perm), BATCH):
            sel = perm[i:i + BATCH]
            gold, role = xt[sel], rt[sel]
            noisy = gold.clone()
            mask = torch.rand_like(noisy) < CORRUPT
            noisy = torch.where(mask, 1.0 - noisy, noisy)
            r1h = torch.nn.functional.one_hot(role, NROLE).float()
            inp = torch.cat([r1h, noisy], dim=1)
            loss = lossf(model(inp), gold)
            opt.zero_grad()
            loss.backward()
            opt.step()
            total += loss.item() * len(sel)
        if ep in (0, 9, 19, 29, 39):
            print(f"epoch {ep}: loss={total/len(xt):.4f}", flush=True)
    sec = round(time.time() - t0, 1)
    ckpt = ROOT / "runs" / "rolecond"
    ckpt.mkdir(parents=True, exist_ok=True)
    torch.save(model.state_dict(), ckpt / "model.pt")
    model.eval()
    with torch.no_grad():
        r1h = torch.nn.functional.one_hot(rh, NROLE).float()
        zeros = torch.zeros_like(xh)          # NO corrupted detail given
        pred = (model(torch.cat([r1h, zeros], dim=1)) > 0).float()
    tp = (pred * xh).sum(dim=1)
    p = pred.sum(dim=1)
    r = xh.sum(dim=1)
    f1 = (2 * tp / (p + r).clamp(min=1)).mean().item()
    produce = pred[:, :V].new_zeros(pred.shape[0])
    names = json.load(open(ROOT / "data-pack/vocab.json", encoding="utf-8"))
    pidx = [i for i, n in enumerate(names) if n.startswith("produce:")]
    produce = pred[:, pidx].sum(dim=1) > 0
    rate = produce.float().mean().item()
    gates = {"f1_pass": f1 >= GATES["pad_excluded_f1_min"],
             "produce_pass": rate >= GATES["produce_rate_min"]}
    result = {"experiment": PRE["experiment"], "card": "OPS-1325",
              "pre_registration": PRE, "epochs": EPOCHS, "seconds": sec,
              "metrics": {"detail_f1": round(f1, 5),
                          "produce_rate": round(rate, 5),
                          "n_heldout": len(xh)},
              "gates": gates,
              "verdict": "watch" if all(gates.values()) else "stop",
              "note": "supervised role-conditioned generator, not NCM"}
    (PACKET / "results.json").write_text(
        json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"role-conditioned: F1={f1:.4f} produce={rate:.4f} "
          f"gates={gates} -> {PACKET}", flush=True)


if __name__ == "__main__":
    main()
