#!/usr/bin/env python3
"""Measure per-level codebook utilisation of the trained pack VQ-VAE.

Diagnostic only (no gate, no training): unique codes, entropy, top-code share
and dead-code fraction at each of the 12 levels on train + held-out pack
variants. Answers whether the L0 collapse is isolated or system-wide.
"""
import json
import math
import os
from pathlib import Path

os.environ["ATEN_CPU_CAPABILITY"] = "default"
os.environ["MKL_ENABLE_INSTRUCTIONS"] = "AVX2"

import torch  # noqa: E402
from omegaconf import OmegaConf  # noqa: E402

ROOT = Path(__file__).resolve().parent
PACKET = ROOT / "packet-util"
PACKET.mkdir(parents=True, exist_ok=True)


def stats(codes, vocab):
    counts = torch.bincount(codes, minlength=vocab).tolist()
    n = sum(counts)
    probs = [c / n for c in counts if c > 0]
    entropy = -sum(p * math.log2(p) for p in probs)
    used = sum(1 for c in counts if c > 0)
    top = max(counts) / n
    return {"unique": used, "vocab": vocab, "utilisation": round(used / vocab, 4),
            "entropy_bits": round(entropy, 4),
            "max_entropy_bits": round(math.log2(vocab), 4),
            "top_code_share": round(top, 4),
            "dead_codes": vocab - used}


def main():
    cfg = OmegaConf.load(ROOT / "configs" / "ncm-pack.yaml")
    import sys
    sys.path.insert(0, ".")
    from ncmthai.train_tokenizer import build_vqvae
    v = build_vqvae(cfg)
    sd = torch.load(ROOT / "runs/ncm-pack/tokenizer.pt", map_location="cpu",
                    weights_only=False)
    v.load_state_dict(sd["model"])
    v.eval()
    out = {"experiment": "ncm-code-blocks-pack-codebook-util",
           "card": "OPS-1325", "status": "diagnostic, no gate",
           "paid_spend_usd": 0.0, "splits": {}}
    with torch.no_grad():
        for split, path in (("train", "data-pack/pack_train.pt"),
                            ("heldout", "data-pack/pack_heldout.pt")):
            ids = torch.load(ROOT / path, weights_only=False)["ids"]
            ids = ids[:600] if split == "train" else ids[:200]
            codes = torch.cat([
                v.encode(ids[i:i + 64])
                for i in range(0, len(ids), 64)], dim=0)
            vocabs = v.vq.vqvae_vocab_sizes
            levels = list(v.vq.levels)
            off = 0
            per_level = []
            for k, length in enumerate(levels):
                per_level.append(stats(codes[:, off:off + length].reshape(-1),
                                       int(vocabs[k])))
                off += int(length)
            out["splits"][split] = {
                "n": int(codes.shape[0]),
                "levels": per_level}
    (PACKET / "results.json").write_text(
        json.dumps(out, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    for split, d in out["splits"].items():
        us = [l["unique"] for l in d["levels"]]
        en = [l["entropy_bits"] for l in d["levels"]]
        print(f"{split}: unique codes per level={us}")
        print(f"{split}: entropy bits per level={en}")
    print(f"-> {PACKET}")


if __name__ == "__main__":
    main()
