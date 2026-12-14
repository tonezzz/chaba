#!/usr/bin/env python3
"""Supervised block-identity tokenizer: force level-0 codes to encode the role.

Uses the real VQVAE with an auxiliary soft-assignment cross-entropy on level 0
against the pack's block role (24 classes, from the 71 real packs). Gates
declared BEFORE training: pad-excluded reconstruction >= 0.50, codebook usage
>= 5 mean unique codes with >= 6 multi-code levels. CPU only, no paid spend.
"""
import json
import os
import time
from pathlib import Path

os.environ["ATEN_CPU_CAPABILITY"] = "default"
os.environ["MKL_ENABLE_INSTRUCTIONS"] = "AVX2"

import torch
import torch.nn.functional as F
from omegaconf import OmegaConf

ROOT = Path(__file__).resolve().parent
RUNS = ROOT / "runs" / "ncm-supervised"
PACKET = ROOT / "packet-supervised-tokenizer"
PACKET.mkdir(parents=True, exist_ok=True)
RUNS.mkdir(parents=True, exist_ok=True)
GATES = {"pad_excluded_recon_min": 0.50,
         "mean_unique_codes_min": 5.0,
         "min_levels_multi_code": 6}
PRE = {"experiment": "ncm-supervised-block-identity-tokenizer",
       "card": "OPS-1325", "status": "declared before training",
       "gates": GATES,
       "method": "VQVAE + auxiliary soft-assignment CE on level-0 code "
                 "against pack role (24 classes)",
       "budget": {"updates": 400, "batch": 64, "aux_weight": 1.0},
       "rationale": "GPU and CPU both collapsed the unsupervised codebooks; "
                    "supervise block identity directly",
       "paid_spend_usd": 0.0}
(PACKET / "pre-registration.json").write_text(
    json.dumps(PRE, indent=2, sort_keys=True) + "\n", encoding="utf-8")
print("pre-registration written", flush=True)

import sys  # noqa: E402
sys.path.insert(0, ".")
from ncmthai.train_tokenizer import build_vqvae  # noqa: E402
from ncmthai.train_common import make_optimizer, lr_at, set_lr, save_ckpt  # noqa: E402


def role_soft_ce(v, x, roles, temp=0.5):
    z = v._encode_pre_quant(x)
    lv0 = int(v.vq.levels[0])
    z0 = v.vq._down_for_quant(z, 0, lv0)          # [B, lv0, C]
    flat = z0.reshape(-1, z0.shape[-1])
    dist = v.vq._distances(flat, v.vq.embeddings[0].weight)
    probs = F.softmax(-dist / temp, dim=-1).reshape(x.shape[0], lv0, -1)
    return F.cross_entropy(probs.mean(1), roles)


def train(cfg_path):
    cfg = OmegaConf.load(cfg_path)
    t = cfg.training.tokenizer
    torch.manual_seed(int(t.seed))
    data = torch.load(ROOT / "data-pack/pack_cond_train.pt", weights_only=False)
    ids, roles = data["ids"], data["roles"]
    v = build_vqvae(cfg).to("cpu")
    v.train()
    opt = make_optimizer(v, t.peak_lr, tuple(t.betas), t.weight_decay)
    B = int(t.batch_size)
    t0 = time.time()
    for step in range(int(t.updates)):
        set_lr(opt, lr_at(step, t.warmup, t.updates, t.peak_lr, t.min_lr))
        sel = torch.randint(0, len(ids), (B,))
        x, r = ids[sel], roles[sel]
        logits, vq_loss, _, _, _ = v(x)
        recon = F.cross_entropy(logits.reshape(-1, logits.shape[-1]),
                                x.reshape(-1))
        aux = role_soft_ce(v, x, r)
        loss = recon + vq_loss + PRE["budget"]["aux_weight"] * aux
        opt.zero_grad(set_to_none=True)
        loss.backward()
        torch.nn.utils.clip_grad_norm_(v.parameters(), t.grad_clip)
        opt.step()
        if step % 50 == 0 or step == int(t.updates) - 1:
            print(f"step {step}: loss={loss.item():.4f} "
                  f"recon={recon.item():.4f} vq={vq_loss.item():.4f} "
                  f"role_ce={aux.item():.4f}", flush=True)
        if int(t.save_every) > 0 and (step + 1) % int(t.save_every) == 0:
            save_ckpt(str(RUNS / "tokenizer.pt"), v, step + 1)
    save_ckpt(str(RUNS / "tokenizer.pt"), v, int(t.updates))
    return round(time.time() - t0, 1)


def evaluate(cfg_path):
    cfg = OmegaConf.load(cfg_path)
    v = build_vqvae(cfg)
    sd = torch.load(RUNS / "tokenizer.pt", map_location="cpu",
                    weights_only=False)
    v.load_state_dict(sd["model"])
    v.eval()
    ids = torch.load(ROOT / "data-pack/pack_heldout.pt",
                     weights_only=False)["ids"][:200]
    hits = nonpad = 0
    chunks = []
    with torch.no_grad():
        for i in range(0, len(ids), 32):
            x = ids[i:i + 32]
            out = v(x)[0].argmax(-1)
            m = x != 127
            hits += ((out == x) & m).sum().item()
            nonpad += m.sum().item()
            chunks.append(v.encode(x))
    c = torch.cat(chunks, dim=0)
    uniq, off = [], 0
    for length in v.vq.levels:
        uniq.append(int(torch.unique(c[:, off:off + length].reshape(-1)).numel()))
        off += int(length)
    return {"pad_excluded_acc": round(hits / nonpad, 5),
            "unique_codes": uniq,
            "mean_unique": round(sum(uniq) / len(uniq), 3),
            "levels_multi": sum(1 for x in uniq if x > 1)}


def main():
    cfg = OmegaConf.load(ROOT / "configs/ncm-pack.yaml")
    t = cfg.training.tokenizer
    t.updates, t.batch_size, t.seed = 400, 64, 45
    t.log_every, t.save_every = 50, 100
    cfg.data.train = str(ROOT / "data-pack/pack_cond_train.pt")
    cfg.out.dir = str(RUNS)
    p = ROOT / "configs/ncm-supervised.yaml"
    OmegaConf.save(cfg, p)
    sec = train(p)
    m = evaluate(p)
    gates = {"recon_pass": m["pad_excluded_acc"] >= GATES["pad_excluded_recon_min"],
             "usage_pass": (m["mean_unique"] >= GATES["mean_unique_codes_min"]
                            and m["levels_multi"] >= GATES["min_levels_multi_code"])}
    out = {"experiment": PRE["experiment"], "card": "OPS-1325",
           "pre_registration": PRE, "seconds": sec, "metrics": m,
           "gates": gates, "verdict": "watch" if all(gates.values()) else "stop",
           "note": "supervised toy tokenizer; no paid spend/GPU"}
    (PACKET / "results.json").write_text(
        json.dumps(out, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"supervised tokenizer: pad_excluded={m['pad_excluded_acc']} "
          f"mean_unique={m['mean_unique']} multi={m['levels_multi']} "
          f"gates={gates} -> {PACKET}", flush=True)


if __name__ == "__main__":
    main()
