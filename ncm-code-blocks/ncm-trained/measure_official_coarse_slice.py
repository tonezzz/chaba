#!/usr/bin/env python3
"""Independent reference: official tokenizer on data-v2[4000:6000].

Matches the pre-registered measurement slice for packet-util-coarse. Uses the
same estimator as train_tokenizer_fixed.measure and the same official
checkpoint/config as packet-util-confirm, so the two references are comparable.
CPU only, no network, no spend.
"""
import json
import os
import sys
from pathlib import Path

os.environ["ATEN_CPU_CAPABILITY"] = "default"

import torch  # noqa: E402
from omegaconf import OmegaConf  # noqa: E402

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, ".")

import ncmthai  # noqa: E402,F401
from ncmthai.train_tokenizer import build_vqvae  # noqa: E402
import train_tokenizer_fixed as base  # noqa: E402


def main():
    ids = torch.load(ROOT / "data-v2/sudoku_train.pt",
                     weights_only=False)["ids"][4000:6000]
    cfg = OmegaConf.load(ROOT.parent / "official-ncm/config.yaml")
    v = build_vqvae(cfg)
    v.load_state_dict(torch.load(
        ROOT.parent / "official-ncm/tokenizer.pt", map_location="cpu",
        weights_only=False)["model"], strict=True)
    m = base.measure(v, ids, batch=64)
    coarse = round(sum(p["utilisation"] for p in m["levels"][:5]) / 5, 4)
    out = {"slice": "data-v2[4000:6000] (2000 fresh boards)",
           "official": m,
           "coarse_0_4_mean_utilisation": coarse,
           "paid_spend_usd": 0.0}
    print(json.dumps(out, indent=2, sort_keys=True), flush=True)


if __name__ == "__main__":
    main()
