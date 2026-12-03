#!/usr/bin/env python3
"""Reconstruction accuracy for a trained VQ-VAE tokenizer.

Usage: eval_recon.py [--config configs/ncm-smoke.yaml]
                     [--ckpt runs/ncm-smoke] [--data data/sudoku_train.pt]
"""
import argparse
import json
import sys

import torch
from omegaconf import OmegaConf

sys.path.insert(0, ".")
from ncmthai.train_tokenizer import build_vqvae

ap = argparse.ArgumentParser()
ap.add_argument("--config", default="configs/ncm-smoke.yaml")
ap.add_argument("--ckpt", default="runs/ncm-smoke")
ap.add_argument("--data", default="data/sudoku_train.pt")
ap.add_argument("--n", type=int, default=200)
a = ap.parse_args()

cfg = OmegaConf.load(a.config)
v = build_vqvae(cfg)
sd = torch.load(f"{a.ckpt}/tokenizer.pt", map_location="cpu",
                weights_only=False)
v.load_state_dict(sd["model"])
v.eval()
d = torch.load(a.data, weights_only=False)
x = d["ids"][:a.n]
with torch.no_grad():
    logits = v(x)[0]
acc = (logits.argmax(-1) == x).float().mean().item()
ce = torch.nn.functional.cross_entropy(
    logits.reshape(-1, logits.shape[-1]), x.reshape(-1)).item()
print("RECON_RESULT " + json.dumps({"recon_acc": round(acc, 5),
                                    "recon_ce": round(ce, 4),
                                    "n": int(x.shape[0]),
                                    "config": a.config, "ckpt": a.ckpt}))
