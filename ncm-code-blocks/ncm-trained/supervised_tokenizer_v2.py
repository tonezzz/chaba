#!/usr/bin/env python3
"""Corrected supervised tokenizer: normalized cosine role assignments.

Previous failure: VQ codebook norms exploded (std 1784), so softmax always
selected one irrelevant code and role CE stayed at ln(128)=4.865. This
formulation uses L2-normalized cosine logits with tau=0.1 so assignments stay
calibrated and gradients reach the encoder/codebook.

Pre-registered gates (declared before training):
  TRAIN: role CE < 4.0 at step 400 (ln(128)=4.865, ln(24)=3.178)
  FINAL: pad-excluded recon >= 0.50, mean unique codes >= 5, >= 6 multi levels
  EARLY STOP: if role CE > 4.5 at step 100, stop (declared here)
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
RUNS = ROOT / "runs" / "ncm-supervised-v2"
PACKET = ROOT / "packet-supervised-tokenizer-v2"
PACKET.mkdir(parents=True, exist_ok=True)
RUNS.mkdir(parents=True, exist_ok=True)
GATES = {"role_ce_max": 4.0, "early_ce_max_step100": 4.5,
         "pad_excluded_recon_min": 0.50, "mean_unique_codes_min": 5.0,
         "min_levels_multi_code": 6}
PRE = {"experiment": "ncm-supervised-block-identity-tokenizer-v2",
       "card": "OPS-1325", "status": "declared before training",
       "gates": GATES,
       "fix": "L2-normalized cosine assignments (tau=0.1) replacing raw "
              "squared-distance softmax; previous codebook norms exploded",
       "budget": {"updates": 400, "batch": 64, "aux_weight": 1.0},
       "paid_spend_usd": 0.0}
(PACKET / "pre-registration.json").write_text(
    json.dumps(PRE, indent=2, sort_keys=True) + "\n", encoding="utf-8")
print("pre-registration written", flush=True)

import sys  # noqa: E402
sys.path.insert(0, ".")
from ncmthai.train_tokenizer import build_vqvae  # noqa: E402
from ncmthai.train_common import make_optimizer, lr_at, set_lr, save_ckpt  # noqa: E402


def role_soft_ce(v, x, roles, tau=0.1):
    z = v._encode_pre_quant(x)
    lv0 = int(v.vq.levels[0])
    z0 = v.vq._down_for_quant(z, 0, lv0)
    flat = z0.reshape(-1, z0.shape[-1])
    w = v.vq.embeddings[0].weight
    logits = (F.normalize(flat, dim=-1) @ F.normalize(w, dim=-1).T) / tau
    probs = F.softmax(logits, dim=-1).reshape(x.shape[0], lv0, -1).mean(1)
    return F.cross_entropy(probs, roles)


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
    ce100 = ce400 = None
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
        if step in (0, 100, 200, 300, 399):
            print(f"step {step}: loss={loss.item():.4f} "
                  f"recon={recon.item():.4f} vq={vq_loss.item():.4f} "
                  f"role_ce={aux.item():.4f}", flush=True)
        if step == 100:
            ce100 = aux.item()
        if step == 399:
            ce400 = aux.item()
        if step == 100 and ce100 > GATES["early_ce_max_step100"]:
            save_ckpt(str(RUNS / "tokenizer.pt"), v, step + 1)
            return round(time.time() - t0, 1), ce100, ce400, True
        if int(t.save_every) > 0 and (step + 1) % int(t.save_every) == 0:
            save_ckpt(str(RUNS / "tokenizer.pt"), v, step + 1)
    save_ckpt(str(RUNS / "tokenizer.pt"), v, int(t.updates))
    return round(time.time() - t0, 1), ce100, ce400, False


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
    cfg = OmegaConf.load(ROOT / "configs/ncm-supervised.yaml")
    t = cfg.training.tokenizer
    t.updates, t.batch_size, t.seed = 400, 64, 46
    t.log_every, t.save_every = 50, 100
    cfg.out.dir = str(RUNS)
    p = ROOT / "configs/ncm-supervised-v2.yaml"
    OmegaConf.save(cfg, p)
    sec, ce100, ce400, early = train(p)
    m = evaluate(p)
    gates = {
        "train_ce_pass": (not early) and ce400 is not None
                         and ce400 < GATES["role_ce_max"],
        "recon_pass": m["pad_excluded_acc"] >= GATES["pad_excluded_recon_min"],
        "usage_pass": (m["mean_unique"] >= GATES["mean_unique_codes_min"]
                       and m["levels_multi"] >= GATES["min_levels_multi_code"])}
    out = {"experiment": PRE["experiment"], "card": "OPS-1325",
           "pre_registration": PRE, "seconds": sec,
           "role_ce_step100": ce100, "role_ce_step400": ce400,
           "early_stopped": early, "metrics": m, "gates": gates,
           "verdict": "watch" if all(gates.values()) else "stop",
           "note": "corrected toy tokenizer; no paid spend/GPU"}
    (PACKET / "results.json").write_text(
        json.dumps(out, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"supervised v2: ce100={ce100} ce400={ce400} early={early} "
          f"pad_excluded={m['pad_excluded_acc']} mean_unique={m['mean_unique']} "
          f"gates={gates} -> {PACKET}", flush=True)


if __name__ == "__main__":
    main()
