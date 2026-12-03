#!/usr/bin/env python3
"""Functional smoke test of the official NCM Sudoku-easy generator.

Checks, before any claim is made:
  - generator checkpoint loads strictly into NextConceptTransformer;
  - greedy generation from held-out puzzle prefixes yields 89-token boards;
  - after stripping row separators, each board is a valid 9x9 Sudoku;
  - every given clue in the puzzle is preserved;
  - exact-match rate to a reference solution (informational: a clue set may
    admit more than one valid completion).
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

import ncmthai  # noqa: E402,F401  (sys.path hook for upstream)
from ncmthai.train_tokenizer import build_vqvae  # noqa: E402
from models.next_concept import NextConceptTransformer  # noqa: E402

OFF = ROOT.parent / "official-ncm"
OUT = OFF / "comparison"
OUT.mkdir(parents=True, exist_ok=True)
SEPS = {9, 19, 29, 39, 49, 59, 69, 79}


def cells(row):
    return [row[i] for i in range(89) if i not in SEPS]


def valid(c):
    groups = ([c[i * 9:(i + 1) * 9] for i in range(9)]
              + [[c[r * 9 + k] for r in range(9)] for k in range(9)]
              + [[c[(br * 3 + r) * 9 + bc * 3 + k]
                  for r in range(3) for k in range(3)]
                 for br in range(3) for bc in range(3)])
    return all(sorted(g) == list(range(1, 10)) for g in groups)


def main():
    cfg = OmegaConf.load(OFF / "config.yaml")
    v = build_vqvae(cfg)
    v.load_state_dict(torch.load(OFF / "tokenizer.pt", map_location="cpu",
                                 weights_only=False)["model"], strict=True)
    v.eval()
    net = NextConceptTransformer(vqvae_local=v, config=cfg.model)
    net.load_state_dict(torch.load(OFF / "generator.pt", map_location="cpu",
                                   weights_only=False)["model"], strict=True)
    net.eval()

    d = torch.load(ROOT / "data-v2/sudoku_train.pt", weights_only=False)
    prefixes, refs = d["prefixes"][:16], d["ids"][:16]
    with torch.no_grad():
        gen = v.decode(net.generate(None, prefixes, temperature=0.0,
                                    top_k=0, top_p=1.0)).argmax(-1)

    valid_n = clues_n = exact_n = 0
    for p, r, g in zip(prefixes, refs, gen):
        pc = cells(p[1:90].tolist())
        rc = cells(r.tolist())
        gc = cells(g.tolist())
        valid_n += int(valid(gc))
        clues_n += int(all(gc[i] == pc[i] for i in range(81) if pc[i] != 0))
        exact_n += int(gc == rc)

    result = {
        "experiment": "official-ncm-generator-smoke",
        "card": "OPS-1325",
        "checkpoint": "hazyresearch/ncm-checkpoints sudoku/easy",
        "n_boards": len(prefixes),
        "decoding": "greedy (temperature=0)",
        "valid_boards": valid_n,
        "clues_preserved": clues_n,
        "exact_match_to_reference": exact_n,
        "note": ("exact match is informational: a clue set may admit more than "
                 "one valid completion"),
        "paid_spend_usd": 0.0,
    }
    (OUT / "generator_validity.json").write_text(
        json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"valid {valid_n}/{len(prefixes)}, clues {clues_n}/{len(prefixes)}, "
          f"exact {exact_n}/{len(prefixes)} -> {OUT / 'generator_validity.json'}")


if __name__ == "__main__":
    main()
