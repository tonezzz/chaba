#!/usr/bin/env python3
"""Verify codebook collapse: direct VQ-VAE forward vs code-only decode.

Same held-out pack variants, same checkpoint. Direct path = v(x)[0].
Code-only path = v.encode(x) -> idx_to_zhats -> decoder(zl[-1]).
If codes are genuinely collapsed, code-only accuracy should be near chance
while direct accuracy stays ~0.837; if both are ~0.837, the earlier
codebook flattening/split was wrong and collapse was over-reported.
"""
import json
import os
from pathlib import Path

os.environ["ATEN_CPU_CAPABILITY"] = "default"
os.environ["MKL_ENABLE_INSTRUCTIONS"] = "AVX2"

import torch  # noqa: E402
from omegaconf import OmegaConf  # noqa: E402

ROOT = Path(__file__).resolve().parent
PACKET = ROOT / "packet-util-verify"
PACKET.mkdir(parents=True, exist_ok=True)


def main():
    import sys
    sys.path.insert(0, ".")
    from ncmthai.train_tokenizer import build_vqvae
    cfg = OmegaConf.load(ROOT / "configs" / "ncm-pack.yaml")
    v = build_vqvae(cfg)
    sd = torch.load(ROOT / "runs/ncm-pack/tokenizer.pt", map_location="cpu",
                    weights_only=False)
    v.load_state_dict(sd["model"])
    v.eval()
    ids = torch.load(ROOT / "data-pack/pack_heldout.pt",
                     weights_only=False)["ids"][:200]
    direct, code_only = [], []
    with torch.no_grad():
        for i in range(0, len(ids), 32):
            x = ids[i:i + 32]
            direct.append((v(x)[0].argmax(-1) == x).float().mean().item())
            codes = v.encode(x)
            _, zl = v.vq.idx_to_zhats(codes, return_zlevels=True)
            out = v.decoder(zl[-1])
            code_only.append((out.argmax(-1) == x).float().mean().item())
    d = round(sum(direct) / len(direct), 5)
    c = round(sum(code_only) / len(code_only), 5)
    result = {"experiment": "ncm-codebook-collapse-verification",
              "card": "OPS-1325", "n": len(ids),
              "direct_forward_acc": d, "code_only_acc": c,
              "interpretation": (
                  "collapse confirmed" if d - c > 0.3 else
                  "collapse NOT confirmed: earlier level split likely wrong"),
              "paid_spend_usd": 0.0}
    (PACKET / "results.json").write_text(
        json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"direct={d} code_only={c} -> {result['interpretation']} -> {PACKET}")


if __name__ == "__main__":
    main()
