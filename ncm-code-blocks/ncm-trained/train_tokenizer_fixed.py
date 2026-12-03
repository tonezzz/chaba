#!/usr/bin/env python3
"""Pre-registered CPU retrain: k-means codebook init + relative dead-code restart.

Intervention (packet-util-fix/pre-registration.json):
  (a) kmeans_init_level() per level from encoded latent samples;
  (b) per-level RELATIVE dead-code restart: revive codes whose EMA cluster
      size drops below 25% of that level's maximum, seeded from current latents.
Everything else matches configs/ncm-v2.yaml and the original 250-update run.

Writes runs/ncm-v2-fixed/tokenizer.pt and packet-util-fix/results.json.
CPU only, no network, no paid spend.
"""
import argparse
import json
import math
import os
import sys
import types
from pathlib import Path

os.environ["ATEN_CPU_CAPABILITY"] = "default"
os.environ["MKL_ENABLE_INSTRUCTIONS"] = "AVX2"

import torch  # noqa: E402
from omegaconf import OmegaConf  # noqa: E402

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, ".")

import ncmthai  # noqa: E402,F401  (sys.path hook for upstream)
from ncmthai.train_tokenizer import build_vqvae  # noqa: E402
from ncmthai.train_common import (  # noqa: E402
    Log, lr_at, make_optimizer, save_ckpt, set_lr)

CFG_PATH = ROOT / "configs/ncm-v2.yaml"
OUT = ROOT / "runs/ncm-v2-fixed"
PACKET = ROOT / "packet-util-fix"
REL_RESTART_FRAC = 0.25
KM_BATCHES, KM_BATCH, KM_ITERS = 8, 64, 8


@torch.no_grad()
def collect_level_samples(v, ids, seed=42):
    """Collect the pre-quant residual latents that each level actually quantizes."""
    v.eval()
    g = torch.Generator().manual_seed(seed)
    n_levels = len(v.vq.levels)
    buckets = [[] for _ in range(n_levels)]
    L = v.vq.levels[-1]
    C = v.embed_dim
    for _ in range(KM_BATCHES):
        x = ids[torch.randint(0, len(ids), (KM_BATCH,), generator=g)]
        z = v.encode_z(x)                      # includes pre-quant GroupNorm
        z_rest = z.clone()
        for i, level in enumerate(v.vq.levels):
            if i != n_levels - 1:
                flat = v.vq._down_for_quant(z_rest, i, level).reshape(-1, C)
            else:
                flat = z_rest.reshape(-1, C)
            buckets[i].append(flat.clone())
            dist = v.vq._distances(flat, v.vq.embeddings[i].weight)
            idx = dist.argmin(1).view(KM_BATCH, level)
            q = v.vq.embeddings[i](idx)
            q = (q if i == n_levels - 1
                 else v.vq._up_to_full(q, i, L))
            q = v.vq._apply_quant_resi(q, i)
            z_rest = z_rest - q
    return [torch.cat(b, dim=0) for b in buckets]


def install_relative_restart(v, rel=REL_RESTART_FRAC):
    """Replace the absolute threshold with a per-level relative one."""
    def relative_restart(self, flat_input, ema_cs, ema_w, emb_i):
        thr = max(1.0, rel * float(ema_cs.max().item()))
        dead = ema_cs < thr
        n = int(dead.sum().item())
        if n == 0 or flat_input.shape[0] == 0:
            return
        src = torch.randint(0, flat_input.shape[0], (n,), device=flat_input.device)
        new_vecs = flat_input[src].to(emb_i.weight.dtype)
        emb_i.weight.data[dead] = new_vecs
        ema_w[dead] = new_vecs
        ema_cs[dead] = thr

    v.vq.restart_threshold = 1.0   # makes forward() call the hook
    v.vq._rel_restart_frac = rel
    v.vq._restart_dead_codes = types.MethodType(relative_restart, v.vq)


def measure(v, ids, batch=32):
    """Same estimator as compare_official_util.py: recon acc + per-level usage."""
    v.eval()
    chunks, hits, total = [], 0, 0
    with torch.no_grad():
        for i in range(0, len(ids), batch):
            x = ids[i:i + batch]
            logits, *_ = v(x)
            hits += (logits.argmax(-1) == x).sum().item()
            total += x.numel()
            chunks.append(v.encode(x))
    codes = torch.cat(chunks, dim=0)
    off, per = 0, []
    for k, length in enumerate(v.vq.levels):
        seg = codes[:, off:off + length].reshape(-1)
        vocab = int(v.vq.vqvae_vocab_sizes[k])
        counts = torch.bincount(seg, minlength=vocab).tolist()
        n = sum(counts)
        used = sum(1 for c in counts if c > 0)
        probs = [c / n for c in counts if c > 0]
        ent = -sum(p * math.log2(p) for p in probs)
        per.append({"unique": used, "vocab": vocab,
                    "utilisation": round(used / vocab, 4),
                    "entropy_bits": round(ent, 4),
                    "top_share": round(max(counts) / n, 4)})
        off += int(length)
    return {"recon_acc": round(hits / total, 5),
            "mean_utilisation": round(
                sum(p["utilisation"] for p in per) / len(per), 4),
            "mean_entropy": round(
                sum(p["entropy_bits"] for p in per) / len(per), 4),
            "n": len(ids), "levels": per}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--stop-at", type=int, default=0,
                    help="stop training at this global step (0 = full budget); "
                         "use 50/100/... to run crash-resilient chunks")
    a = ap.parse_args()

    torch.manual_seed(42)
    cfg = OmegaConf.load(CFG_PATH)
    t = cfg.training.tokenizer
    total = int(t.updates)
    stop_at = a.stop_at or total
    OUT.mkdir(parents=True, exist_ok=True)
    ckpt = OUT / "tokenizer.pt"

    ids = torch.load(ROOT / "data/sudoku_train.pt", weights_only=False)["ids"]
    assert ids.shape[1] == cfg.tokenizer.vqvae.context_length

    v = build_vqvae(cfg)
    opt = make_optimizer(v, t.peak_lr, tuple(t.betas), t.weight_decay)
    if ckpt.exists():
        d = torch.load(ckpt, map_location="cpu", weights_only=False)
        v.load_state_dict(d["model"], strict=True)
        opt.load_state_dict(d["opt"])
        torch.set_rng_state(d["rng"])
        start = int(d["step"])
        print(f"[resume] from step {start} -> {stop_at}", flush=True)
    else:
        start = 0
        # ---- (a) k-means init ---------------------------------------------
        samples = collect_level_samples(v, ids)
        for i, s in enumerate(samples):
            v.vq.kmeans_init_level(i, s, n_iters=KM_ITERS)
        print(f"[init] k-means seeded {len(samples)} levels; "
              f"samples/level={[len(s) for s in samples]}", flush=True)
    # (b) relative dead-code restart is a method patch, not a state_dict entry
    install_relative_restart(v)
    print(f"[init] relative dead-code restart installed (frac="
          f"{REL_RESTART_FRAC})", flush=True)

    # ---- train (all other hyperparameters unchanged) ---------------------
    v.train()
    log = Log("tok-fixed")
    B = int(t.batch_size)
    for step in range(start, stop_at):
        set_lr(opt, lr_at(step, t.warmup, total, t.peak_lr, t.min_lr))
        batch = ids[torch.randint(0, len(ids), (B,))]
        logits, vq_loss, *_ = v(batch)
        recon = torch.nn.functional.cross_entropy(
            logits.float().reshape(-1, logits.shape[-1]), batch.reshape(-1))
        loss = recon + vq_loss
        opt.zero_grad(set_to_none=True)
        loss.backward()
        torch.nn.utils.clip_grad_norm_(v.parameters(), t.grad_clip)
        opt.step()
        if step % int(t.log_every) == 0 or step == stop_at - 1:
            used = [int((getattr(v.vq, f'ema_cluster_size_{i}') >
                         0.5 * float(getattr(v.vq, f'ema_cluster_size_{i}').max())
                         ).sum()) for i in range(len(v.vq.levels))]
            log(step, f"loss={loss.item():.4f} recon={recon.item():.4f} "
                      f"vq={vq_loss.item():.4f} live_codes={used}")
    torch.save({"model": v.state_dict(), "step": stop_at,
                "opt": opt.state_dict(), "rng": torch.get_rng_state()},
               str(ckpt))
    print(f"[ckpt] saved step {stop_at} -> {ckpt}", flush=True)
    if stop_at < total:
        print(f"[chunk] done; run again with --stop-at {stop_at + 50} "
              f"to continue to {min(stop_at + 50, total)}", flush=True)
        return

    # ---- evaluate on both slices -----------------------------------------
    all_ids = torch.load(ROOT / "data-v2/sudoku_train.pt",
                         weights_only=False)["ids"]
    result = {
        "experiment": "ncm-tokenizer-dead-code-fix",
        "card": "OPS-1325",
        "status": "run",
        "intervention": "kmeans_init_level (8 iters) + relative dead-code restart (frac=0.25)",
        "updates": int(t.updates),
        "seed": 42,
        "gate_data": "data-v2[3000:3200] (genuinely unseen)",
        "paid_spend_usd": 0.0,
        "gates": {"primary_min_utilisation": 0.50,
                  "secondary_min_recon_acc": 0.95},
        "gate_slice": measure(v, all_ids[3000:3200]),
        "comparison_slice": measure(v, all_ids[200:400]),
    }
    # Official checkpoint on the same gate slice, for a fair reference.
    off_cfg = OmegaConf.load(ROOT.parent / "official-ncm/config.yaml")
    v_off = build_vqvae(off_cfg)
    v_off.load_state_dict(torch.load(
        ROOT.parent / "official-ncm/tokenizer.pt", map_location="cpu",
        weights_only=False)["model"], strict=True)
    result["official_gate_slice"] = measure(v_off, all_ids[3000:3200])

    g = result["gate_slice"]
    result["gate_outcomes"] = {
        "primary_utilisation": bool(g["mean_utilisation"] >= 0.50),
        "secondary_recon": bool(g["recon_acc"] >= 0.95),
        "both": bool(g["mean_utilisation"] >= 0.50 and g["recon_acc"] >= 0.95),
    }
    PACKET.mkdir(parents=True, exist_ok=True)
    (PACKET / "results.json").write_text(
        json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"GATE slice: util={g['mean_utilisation']} recon={g['recon_acc']} "
          f"-> {'PASS' if result['gate_outcomes']['both'] else 'FAIL'}; "
          f"official util={result['official_gate_slice']['mean_utilisation']} "
          f"recon={result['official_gate_slice']['recon_acc']}", flush=True)
    print(f"results -> {PACKET / 'results.json'}", flush=True)


if __name__ == "__main__":
    main()
