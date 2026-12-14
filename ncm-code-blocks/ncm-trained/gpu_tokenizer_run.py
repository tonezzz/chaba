#!/usr/bin/env python3
"""Free local GTX 1650 run: can GPU training avoid the VQ codebook collapse?

Pre-registered gates (written before training):
  pad-excluded recon >= 0.50; mean unique codes >= 5 and >= 6 multi-code levels.
Bounded to 2h wall time, batch 8 for the 4 GiB GPU (1.2 GiB free).
No paid spend. Run on tony-omen with the open-jev CUDA torch venv.
"""
import json
import os
import subprocess
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
RUNS = ROOT / "runs" / "ncm-gpu"
PACKET = ROOT / "packet-gpu"
PY = os.environ.get("NCM_PY", str(ROOT / ".venv/bin/python"))
GATES = {"pad_excluded_recon_min": 0.50,
         "mean_unique_codes_min": 5.0,
         "min_levels_multi_code": 6,
         "wall_time_cap_s": 7200}
PRE = {"experiment": "ncm-code-blocks-pack-tokenizer-gpu",
       "card": "OPS-1325", "status": "declared before training",
       "gates": GATES, "host": "tony-omen", "gpu": "GTX 1650 4 GiB",
       "budget": {"updates": 400, "batch": 8},
       "rationale": "CPU tokenizers collapsed on pack and Sudoku; test "
                    "whether GPU training at a larger budget avoids collapse",
       "paid_spend_usd": 0.0}
PACKET.mkdir(parents=True, exist_ok=True)
(PACKET / "pre-registration.json").write_text(
    json.dumps(PRE, indent=2, sort_keys=True) + "\n", encoding="utf-8")
print("pre-registration written", flush=True)


def build_config():
    from omegaconf import OmegaConf
    cfg = OmegaConf.load(ROOT / "configs/ncm-pack.yaml")
    t = cfg.training.tokenizer
    t.updates, t.batch_size = 400, 8
    t.seed = 44
    t.log_every, t.save_every = 50, 100
    cfg.out.dir = str(RUNS)
    p = ROOT / "configs/ncm-gpu.yaml"
    OmegaConf.save(cfg, p)
    return p


def evaluate(cfg_path):
    import sys
    import torch
    from omegaconf import OmegaConf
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
    hits = pads = nonpad = 0
    codes = []
    with torch.no_grad():
        for i in range(0, len(ids), 16):
            x = ids[i:i + 16]
            out = v(x)[0].argmax(-1)
            m = x != 127
            hits += ((out == x) & m).sum().item()
            nonpad += m.sum().item()
            pads += (~m).sum().item()
            codes.append(v.encode(x))
    c = torch.cat(codes, dim=0)
    uniq, off = [], 0
    for length in v.vq.levels:
        uniq.append(int(torch.unique(c[:, off:off + length].reshape(-1)).numel()))
        off += int(length)
    return {"pad_excluded_acc": round(hits / nonpad, 5),
            "overall_acc": round(hits / (nonpad + pads), 5),
            "unique_codes": uniq,
            "mean_unique": round(sum(uniq) / len(uniq), 3),
            "levels_multi": sum(1 for x in uniq if x > 1)}


def main():
    RUNS.mkdir(parents=True, exist_ok=True)
    cfg = build_config()
    env = dict(os.environ)
    env.update({"CUDA_VISIBLE_DEVICES": "0", "OMP_NUM_THREADS": "2"})
    t0 = time.time()
    r = subprocess.run(
        [PY, "-u", "-m", "ncmthai.train_tokenizer", "--config", str(cfg),
         "--device", "cuda"],
        cwd=ROOT, env=env, timeout=GATES["wall_time_cap_s"],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    log = (r.stdout or "")[-2000:]
    if r.returncode:
        raise SystemExit(f"GPU training failed rc={r.returncode}: {log}")
    m = evaluate(cfg)
    gates = {"recon_pass": m["pad_excluded_acc"] >= GATES["pad_excluded_recon_min"],
             "usage_pass": (m["mean_unique"] >= GATES["mean_unique_codes_min"]
                            and m["levels_multi"] >= GATES["min_levels_multi_code"])}
    out = {"experiment": PRE["experiment"], "card": "OPS-1325",
           "pre_registration": PRE, "seconds": round(time.time() - t0, 1),
           "train_log_tail": log, "metrics": m, "gates": gates,
           "verdict": "watch" if all(gates.values()) else "stop",
           "note": "free local GPU; no paid spend"}
    (PACKET / "results.json").write_text(
        json.dumps(out, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"GPU tokenizer: pad_excluded={m['pad_excluded_acc']} "
          f"mean_unique={m['mean_unique']} multi={m['levels_multi']} "
          f"gates={gates} -> {PACKET}", flush=True)


if __name__ == "__main__":
    main()
