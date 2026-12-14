#!/usr/bin/env python3
"""NEW pre-registered tokenizer experiment targeting codebook collapse.

Gates declared BEFORE training:
  1. pad-excluded reconstruction accuracy >= 0.50 on held-out pack variants;
  2. mean unique codes per level >= 5, with >= 6 levels using >1 code.

Config changes (anti-collapse): commitment_cost 0.25->0.1, fine_drop 0.5->0.2,
learned_l1_sampling true->false, quant_resi disabled, vqvae dropout 0.3->0.1,
training 250->600 updates, seed 42->43. No paid spend, no GPU.
"""
import json
import math
import os
import subprocess
import time
from pathlib import Path

os.environ["ATEN_CPU_CAPABILITY"] = "default"
os.environ["MKL_ENABLE_INSTRUCTIONS"] = "AVX2"

ROOT = Path(__file__).resolve().parent
PY = ROOT / ".venv/bin/python"
RUNS = ROOT / "runs" / "ncm-pack-v2"
PACKET = ROOT / "packet-pack-v2"
LOG = Path("/tmp/opencode/ncm-pack-tokenizer-v2.log")
GATES = {"pad_excluded_recon_min": 0.50,
         "mean_unique_codes_min": 5.0,
         "min_levels_multi_code": 6}

PRE = {"experiment": "ncm-code-blocks-pack-tokenizer-v2",
       "card": "OPS-1325", "status": "declared before training",
       "gates": GATES,
       "config_changes": {
           "commitment_cost": "0.25 -> 0.1",
           "fine_drop_prob": "0.5 -> 0.2",
           "learned_l1_sampling": "true -> false",
           "quant_resi_enabled": "true -> false",
           "dropout": "0.3 -> 0.1",
           "updates": "250 -> 600", "seed": "42 -> 43"},
       "rationale": "Both prior tokenizers collapsed (Sudoku and pack); "
                    "target codebook usage directly and measure recon "
                    "excluding padding",
       "paid_spend_usd": 0.0}


def build_config():
    from omegaconf import OmegaConf
    cfg = OmegaConf.load(ROOT / "configs" / "ncm-pack.yaml")
    q = cfg.tokenizer.vqvae.vector_quantizer_config
    q.commitment_cost = 0.1
    q.learned_l1_sampling = False
    q.quant_resi.enabled = False
    q.aux.fine_drop.prob = 0.2
    cfg.tokenizer.vqvae.dropout = 0.1
    t = cfg.training.tokenizer
    t.updates, t.batch_size = 600, 64
    t.seed = 43
    t.log_every, t.save_every = 50, 100
    cfg.out.dir = str(RUNS)
    path = ROOT / "configs" / "ncm-pack-v2.yaml"
    OmegaConf.save(cfg, path)
    return path


def evaluate(cfg_path):
    from omegaconf import OmegaConf
    import torch
    import sys
    sys.path.insert(0, ".")
    from ncmthai.train_tokenizer import build_vqvae
    cfg = OmegaConf.load(cfg_path)
    v = build_vqvae(cfg)
    sd = torch.load(RUNS / "tokenizer.pt", map_location="cpu",
                    weights_only=False)
    v.load_state_dict(sd["model"])
    v.eval()
    ids = torch.load(ROOT / "data-pack/pack_heldout.pt",
                     weights_only=False)["ids"][:200]
    mask_all, hit_all, hit_pad, pad_all = 0, 0, 0, 0
    codes_chunks = []
    with torch.no_grad():
        for i in range(0, len(ids), 32):
            x = ids[i:i + 32]
            out = v(x)[0].argmax(-1)
            m = x != 127
            mask_all += m.sum().item()
            hit_all += (out == x).sum().item()
            hit_pad += ((out == x) & m).sum().item()
            pad_all += (~m).sum().item()
            codes_chunks.append(v.encode(x))
    codes = torch.cat(codes_chunks, dim=0)
    uniq = []
    off = 0
    for k, length in enumerate(v.vq.levels):
        seg = codes[:, off:off + length].reshape(-1)
        uniq.append(int(torch.unique(seg).numel()))
        off += int(length)
    return {
        "overall_acc": round(hit_all / (mask_all + pad_all), 5),
        "pad_excluded_acc": round(hit_pad / mask_all, 5),
        "pad_fraction": round(pad_all / (mask_all + pad_all), 4),
        "unique_codes_per_level": uniq,
        "mean_unique": round(sum(uniq) / len(uniq), 3),
        "levels_multi_code": sum(1 for x in uniq if x > 1),
    }


def main():
    PACKET.mkdir(parents=True, exist_ok=True)
    (PACKET / "pre-registration.json").write_text(
        json.dumps(PRE, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print("pre-registration written ->", PACKET, flush=True)
    RUNS.mkdir(parents=True, exist_ok=True)
    cfg_path = build_config()
    t0 = time.time()
    with LOG.open("a", encoding="utf-8") as log:
        log.write(f"\n=== tokenizer v2 start {time.strftime('%Y-%m-%d %H:%M:%S')} ===\n")
        log.flush()
        r = subprocess.run(
            [str(PY), "-u", "-m", "ncmthai.train_tokenizer",
             "--config", str(cfg_path), "--device", "cpu"],
            cwd=ROOT, stdout=log, stderr=subprocess.STDOUT, timeout=10800)
        log.write(f"=== rc={r.returncode} ===\n")
        log.flush()
        if r.returncode:
            raise SystemExit(f"training failed, see {LOG}")
    m = evaluate(cfg_path)
    gates = {
        "recon_pass": m["pad_excluded_acc"] >= GATES["pad_excluded_recon_min"],
        "usage_pass": (m["mean_unique"] >= GATES["mean_unique_codes_min"]
                       and m["levels_multi_code"] >= GATES["min_levels_multi_code"]),
    }
    result = {"experiment": PRE["experiment"], "card": "OPS-1325",
              "pre_registration": PRE, "config": str(cfg_path),
              "seconds": round(time.time() - t0, 1), "metrics": m,
              "gates": gates,
              "verdict": ("watch" if all(gates.values()) else "stop"),
              "note": "anti-collapse attempt; no paid spend/GPU"}
    (PACKET / "results.json").write_text(
        json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"tokenizer v2: pad_excluded={m['pad_excluded_acc']} "
          f"mean_unique={m['mean_unique']} multi_levels={m['levels_multi_code']} "
          f"verdict={result['verdict']} -> {PACKET}", flush=True)


if __name__ == "__main__":
    main()
