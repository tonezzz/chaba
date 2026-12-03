#!/usr/bin/env python3
"""Build a pack-token dataset from the 71 real pack.yml files.

Tokens are the hand-defined structure/content vocabulary from the earlier
local toys. Real packs are augmented by token dropout and occasional swaps
to get CPU-trainable volume; these are SYNTHETIC variants of real packs,
not additional real packs. Held-out packs are excluded from training.
"""
import json
import random
import sys
from pathlib import Path

import torch

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent))
import structure_content as sc  # noqa: E402

VOCAB_SIZE = 128
SEQ_LEN = 64
PAD = 127
OUT = ROOT / "data-pack"


def main():
    records = sc.build_records()
    tokens = sorted({t for r in records for t in r["structure"] | r["content"]})
    assert len(tokens) < VOCAB_SIZE - 3, len(tokens)
    id_of = {t: i for i, t in enumerate(tokens)}
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "vocab.json").write_text(json.dumps(tokens) + "\n",
                                    encoding="utf-8")
    train_packs = [r for i, r in enumerate(records) if i % 7]
    held_packs = [r for i, r in enumerate(records) if not i % 7]

    def make(pack, rng):
        present = pack["structure"] | pack["content"]
        keep = [t for t in present if rng.random() < 0.85]
        if rng.random() < 0.15:
            keep.append(rng.choice(tokens))
        ids = sorted({id_of[t] for t in keep if t in id_of})
        return (ids + [PAD] * SEQ_LEN)[:SEQ_LEN]

    rng = random.Random(42)
    train = [make(r, rng) for r in train_packs for _ in range(90)]
    rng2 = random.Random(99)
    held = [make(r, rng2) for r in held_packs for _ in range(40)]
    torch.save({"ids": torch.tensor(train, dtype=torch.long)},
               OUT / "pack_train.pt")
    torch.save({"ids": torch.tensor(held, dtype=torch.long)},
               OUT / "pack_heldout.pt")
    print(f"vocab={len(tokens)} packs={len(records)} train={len(train)} "
          f"heldout={len(held)} -> {OUT}")


if __name__ == "__main__":
    main()
