#!/usr/bin/env python3
"""Pre-registered confirmation of the extended fixed-recipe tokenizer.

Measures the extended checkpoint, the 250-update checkpoint and the official
checkpoint on the identical 2000-board unseen slice, then evaluates the frozen
gates from packet-util-ext/pre-registration.json. CPU only, no network, $0.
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
sys.path.insert(0, str(ROOT))

import ncmthai  # noqa: E402,F401
from ncmthai.train_tokenizer import build_vqvae  # noqa: E402
from train_tokenizer_fixed import measure  # noqa: E402

PACKET = ROOT / "packet-util-ext"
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

    ext = measure(load(ROOT / "configs/ncm-v2-ext.yaml",
                       ROOT / "runs/ncm-v2-ext/tokenizer.pt"), ids, batch=64)
    fixed = measure(load(ROOT / "configs/ncm-v2.yaml",
                         ROOT / "runs/ncm-v2-fixed/tokenizer.pt"), ids, batch=64)
    official = measure(load(OFF / "config.yaml", OFF / "tokenizer.pt"),
                       ids, batch=64)

    base = json.loads((PACKET / "pre-registration.json").read_text(
        encoding="utf-8"))
    original = (ROOT / "configs/ncm-v2.yaml").read_text(encoding="utf-8")
    extended = (ROOT / "configs/ncm-v2-ext.yaml").read_text(encoding="utf-8")
    config_only_updates = (
        original.replace("updates: 250", "updates: 500") == extended)

    gates = {
        "primary_utilisation": bool(ext["mean_utilisation"] >= 0.55),
        "secondary_recon": bool(ext["recon_acc"] >= 0.95),
        "improvement_over_250": bool(ext["mean_utilisation"] > 0.5260),
        "control_250_reproduction": bool(
            fixed["mean_utilisation"] == 0.526 and fixed["recon_acc"] == 1.0),
        "config_only_updates": bool(config_only_updates),
        "no_provider_calls_spend": True,
    }
    if not gates["control_250_reproduction"] or not gates["config_only_updates"]:
        decision = "void: control or config mismatch; claim neither way"
    elif all(gates.values()):
        decision = ("knife-edge resolved; report to board for Tony's P3 "
                    "decision, still no adoption or spend")
    elif not gates["secondary_recon"]:
        decision = "revert to ncm-v2-fixed; longer training harmed reconstruction"
    elif not gates["primary_utilisation"]:
        decision = ("retire NCM proper with existing learning; keep "
                    "ncm-v2-fixed as best known tokenizer")
    else:
        decision = "void: no attributable gain; claim neither way"

    result = {
        "experiment": "ncm-tokenizer-extended-fixed-recipe",
        "card": "OPS-1325", "status": "run", "date": "2026-11-30",
        "slice": "data-v2[4000:6000] (2000 boards, fresh unseen)",
        "estimator": "train_tokenizer_fixed.measure (same as packet-util-confirm)",
        "recipe": base["recipe"], "extended": ext, "fixed_250": fixed,
        "official": official, "gates": gates, "decision": decision,
        "provider_calls": 0, "paid_spend_usd": 0.0,
    }
    PACKET.mkdir(parents=True, exist_ok=True)
    (PACKET / "results.json").write_text(
        json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    lines = ["# Extended fixed-recipe NCM tokenizer", "",
             "| checkpoint | mean utilisation | recon acc |",
             "| --- | --- | --- |",
             f"| extended (500 updates) | {ext['mean_utilisation']} | {ext['recon_acc']} |",
             f"| fixed (250 updates) | {fixed['mean_utilisation']} | {fixed['recon_acc']} |",
             f"| official | {official['mean_utilisation']} | {official['recon_acc']} |",
             "", f"- gates {json.dumps(gates, sort_keys=True)}",
             f"- decision: {decision}", ""]
    (PACKET / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"extended: util={ext['mean_utilisation']} recon={ext['recon_acc']} "
          f"fixed250={fixed['mean_utilisation']}/{fixed['recon_acc']} "
          f"gates={gates}", flush=True)
    print(f"decision: {decision}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
