#!/usr/bin/env python3
"""Compare codebook utilisation: Sudoku v2 tokenizer vs pack tokenizer.

Same measurement (unique codes, entropy) on 600 examples per split.
Sudoku has no padding, so this tests whether collapse is inherent to the
trainer/config or caused by the pack data/augmentation.
"""
import json
import math
import os
import sys
from pathlib import Path

os.environ["ATEN_CPU_CAPABILITY"] = "default"
os.environ["MKL_ENABLE_INSTRUCTIONS"] = "AVX2"

import torch  # noqa: E402
from omegaconf import OmegaConf  # noqa: E402

ROOT = Path(__file__).resolve().parent
PACKET = ROOT / "packet-util-compare"
PACKET.mkdir(parents=True, exist_ok=True)


def stats(codes, vocab):
    counts = torch.bincount(codes, minlength=vocab).tolist()
    n = sum(counts)
    probs = [c / n for c in counts if c > 0]
    entropy = -sum(p * math.log2(p) for p in probs)
    used = sum(1 for c in counts if c > 0)
    return {"unique": used, "utilisation": round(used / vocab, 4),
            "entropy_bits": round(entropy, 4),
            "top_code_share": round(max(counts) / n, 4)}


def measure(config, ckpt, data):
    sys.path.insert(0, ".")
    from ncmthai.train_tokenizer import build_vqvae
    cfg = OmegaConf.load(ROOT / config)
    v = build_vqvae(cfg)
    sd = torch.load(ROOT / ckpt / "tokenizer.pt", map_location="cpu",
                    weights_only=False)
    v.load_state_dict(sd["model"])
    v.eval()
    ids = torch.load(ROOT / data, weights_only=False)["ids"][:600]
    with torch.no_grad():
        codes = torch.cat([v.encode(ids[i:i + 32])
                           for i in range(0, len(ids), 32)], dim=0)
    off, out = 0, []
    for k, length in enumerate(v.vq.levels):
        out.append(stats(codes[:, off:off + length].reshape(-1),
                         int(v.vq.vqvae_vocab_sizes[k])))
        off += int(length)
    return out


def main():
    sudoku = measure("configs/ncm-v2.yaml", "runs/ncm-v2",
                     "data-v2/sudoku_train.pt")
    pack = json.loads((ROOT / "packet-util/results.json").read_text(
        encoding="utf-8"))["splits"]["train"]["levels"]
    result = {
        "experiment": "ncm-codebook-utilisation-sudoku-vs-pack",
        "card": "OPS-1325", "n_per_tokenizer": 600,
        "sudoku_unique": [l["unique"] for l in sudoku],
        "sudoku_entropy": [l["entropy_bits"] for l in sudoku],
        "pack_unique": [l["unique"] for l in pack],
        "pack_entropy": [l["entropy_bits"] for l in pack],
        "interpretation": (
            "collapse is pack-specific" if
            sum(l["unique"] for l in sudoku) > sum(l["unique"] for l in pack)
            + 10 else "collapse is common to both tokenizers"),
        "paid_spend_usd": 0.0,
    }
    (PACKET / "results.json").write_text(
        json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print("sudoku unique:", result["sudoku_unique"])
    print("pack   unique:", result["pack_unique"])
    print(result["interpretation"], "->", PACKET)


if __name__ == "__main__":
    main()
