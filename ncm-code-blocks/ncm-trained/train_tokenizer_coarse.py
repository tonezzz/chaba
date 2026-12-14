#!/usr/bin/env python3
"""Pre-registered coarse-level intervention: stronger dead-code restart on levels 0-4.

Reuses the packet-util-fix recipe verbatim except the restart fraction:
0.50 for levels 0-4, 0.25 for levels 5-11. CPU only, no network, no spend.
Crash-resilient 50-step chunks with model + optimizer + RNG checkpoints.
"""
import argparse
import json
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

import ncmthai  # noqa: E402,F401
import train_tokenizer_fixed as base  # noqa: E402  (helpers + measure)
from ncmthai.train_tokenizer import build_vqvae  # noqa: E402
from ncmthai.train_common import Log, lr_at, make_optimizer, set_lr  # noqa: E402

OUT = ROOT / "runs/ncm-v2-coarse"
PACKET = ROOT / "packet-util-coarse"
COARSE_FRAC, FINE_FRAC = 0.50, 0.25
N_COARSE = 5


def install_coarse_restart(v):
    def relative_restart(self, flat_input, ema_cs, ema_w, emb_i):
        idx = next(i for i, e in enumerate(self.embeddings) if e is emb_i)
        rel = COARSE_FRAC if idx < N_COARSE else FINE_FRAC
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

    v.vq.restart_threshold = 1.0
    v.vq._restart_dead_codes = types.MethodType(relative_restart, v.vq)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--stop-at", type=int, default=0)
    a = ap.parse_args()

    torch.manual_seed(42)
    cfg = OmegaConf.load(base.CFG_PATH)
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
        samples = base.collect_level_samples(v, ids)
        for i, s in enumerate(samples):
            v.vq.kmeans_init_level(i, s, n_iters=base.KM_ITERS)
        print(f"[init] k-means seeded {len(samples)} levels", flush=True)
    install_coarse_restart(v)
    print(f"[init] coarse restart frac={COARSE_FRAC} (levels 0-{N_COARSE-1}), "
          f"fine={FINE_FRAC}", flush=True)

    v.train()
    log = Log("tok-coarse")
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
        print(f"[chunk] done; run again with --stop-at {stop_at + 50}", flush=True)
        return

    # ---- evaluate on the pre-registered fresh slice ---------------------
    all_ids = torch.load(ROOT / "data-v2/sudoku_train.pt",
                         weights_only=False)["ids"][4000:6000]
    coarse_out = base.measure(v, all_ids, batch=64)
    coarse_mean = round(sum(p["utilisation"] for p in coarse_out["levels"][:5]) / 5, 4)
    result = {
        "experiment": "ncm-tokenizer-coarse-level-restart",
        "card": "OPS-1325",
        "status": "run",
        "date": "2026-11-29",
        "slice": "data-v2[4000:6000] (2000 fresh boards)",
        "gates": {"primary_min_utilisation": 0.55,
                  "secondary_min_coarse_0_4": 0.25,
                  "tertiary_min_recon_acc": 0.95},
        "fixed": coarse_out,
        "coarse_0_4_mean_utilisation": coarse_mean,
        "paid_spend_usd": 0.0,
    }
    result["gate_outcomes"] = {
        "primary_utilisation": bool(coarse_out["mean_utilisation"] >= 0.55),
        "secondary_coarse": bool(coarse_mean >= 0.25),
        "tertiary_recon": bool(coarse_out["recon_acc"] >= 0.95),
    }
    result["gate_outcomes"]["all"] = all(result["gate_outcomes"].values())
    if result["gate_outcomes"]["all"]:
        result["decision"] = "all gates pass; NCM proper earns a serious further look (no adoption)"
    elif not result["gate_outcomes"]["tertiary_recon"]:
        result["decision"] = "recon degraded; revert to packet-util-fix recipe as best known"
    else:
        result["decision"] = "leave parked; record the coarse-level ceiling"
    PACKET.mkdir(parents=True, exist_ok=True)
    (PACKET / "results.json").write_text(
        json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"fixed: util={coarse_out['mean_utilisation']} coarse0-4={coarse_mean} "
          f"recon={coarse_out['recon_acc']}", flush=True)
    print(f"gates: {result['gate_outcomes']} -> {result['decision']}", flush=True)


if __name__ == "__main__":
    main()
