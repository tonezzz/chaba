#!/usr/bin/env python3
"""Pre-registered confirmation: utilisation on 2000 fresh unseen boards.

Loads the corrected tokenizer and the official checkpoint, measures both on
data-v2[4000:6000] with the identical estimator used in the earlier packets,
and evaluates the pre-registered gates. CPU only, no network, no spend.
"""
import json
import os
import sys
from pathlib import Path

os.environ["ATEN_CPU_CAPABILITY"] = "default"
os.environ["MKL_ENABLE_INSTRUCTIONS"] = "AVX2"

import torch  # noqa: E402
from omegaconf import OmegaConf  # noqa: E402

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, ".")

import ncmthai  # noqa: E402,F401
from ncmthai.train_tokenizer import build_vqvae  # noqa: E402
from train_tokenizer_fixed import measure  # noqa: E402

OUT = ROOT / "packet-util-confirm"
OFF = ROOT.parent / "official-ncm"


def load(config, ckpt):
    cfg = OmegaConf.load(config)
    v = build_vqvae(cfg)
    v.load_state_dict(torch.load(ckpt, map_location="cpu",
                                 weights_only=False)["model"], strict=True)
    v.eval()
    return v


def main():
    ids = torch.load(ROOT / "data-v2/sudoku_train.pt",
                     weights_only=False)["ids"][4000:6000]
    assert len(ids) == 2000

    v_fixed = load(ROOT / "configs/ncm-v2.yaml",
                   ROOT / "runs/ncm-v2-fixed/tokenizer.pt")
    v_off = load(OFF / "config.yaml", OFF / "tokenizer.pt")
    fixed = measure(v_fixed, ids, batch=64)
    official = measure(v_off, ids, batch=64)

    coarse = [p["utilisation"] for p in fixed["levels"][:5]]
    result = {
        "experiment": "ncm-tokenizer-utilisation-confirmation",
        "card": "OPS-1325",
        "status": "run",
        "date": "2026-11-29",
        "slice": "data-v2[4000:6000] (2000 boards, fresh unseen)",
        "gates": {"primary_min_utilisation": 0.55,
                  "secondary_min_recon_acc": 0.95},
        "fixed": fixed,
        "official": official,
        "coarse_levels_0_4_mean_utilisation": round(
            sum(coarse) / len(coarse), 4),
        "paid_spend_usd": 0.0,
    }
    result["gate_outcomes"] = {
        "primary_utilisation": bool(fixed["mean_utilisation"] >= 0.55),
        "secondary_recon": bool(fixed["recon_acc"] >= 0.95),
        "both": bool(fixed["mean_utilisation"] >= 0.55
                     and fixed["recon_acc"] >= 0.95),
    }
    u = fixed["mean_utilisation"]
    if result["gate_outcomes"]["both"]:
        result["decision"] = "gates pass; proceed to coarse-level intervention"
    elif u >= 0.50:
        result["decision"] = "knife-edge; NCM proper stays parked"
    else:
        result["decision"] = "previous gate was small-sample artifact; retire NCM proper"
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "results.json").write_text(
        json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"fixed: util={fixed['mean_utilisation']} recon={fixed['recon_acc']} "
          f"coarse0-4={result['coarse_levels_0_4_mean_utilisation']}", flush=True)
    print(f"official: util={official['mean_utilisation']} "
          f"recon={official['recon_acc']}", flush=True)
    print(f"gates: {result['gate_outcomes']} -> {result['decision']}", flush=True)
    print(f"-> {OUT / 'results.json'}", flush=True)


if __name__ == "__main__":
    main()
