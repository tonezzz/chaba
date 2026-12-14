#!/usr/bin/env python3
"""Build role-conditioned data: augmented pack variants + source block role.

Reuses the real-pack vocabulary from data-pack/vocab.json. Augmented variants
carry the block role of their source pack, so a generator can be conditioned
on the Jev/nest-style block choice directly (Variant B premise).
"""
import json
import random
import sys
from pathlib import Path

import torch

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent))
import structure_content as sc  # noqa: E402

SEQ = 64
PAD = 127
OUT = ROOT / "data-pack"


def main():
    records = sc.build_records()
    names = json.load(open(OUT / "vocab.json", encoding="utf-8"))
    id_of = {t: i for i, t in enumerate(names)}
    roles = sorted({r["role"] for r in records})
    role_of = {r: i for i, r in enumerate(roles)}
    (OUT / "roles.json").write_text(json.dumps(roles) + "\n", encoding="utf-8")

    def make(pack, rng):
        present = pack["structure"] | pack["content"]
        keep = [t for t in present if rng.random() < 0.85]
        if rng.random() < 0.15:
            keep.append(rng.choice(names))
        ids = sorted({id_of[t] for t in keep if t in id_of})
        return (ids + [PAD] * SEQ)[:SEQ]

    rng = random.Random(42)
    train, train_roles = [], []
    for i, r in enumerate(records):
        if not i % 7:
            continue
        for _ in range(90):
            train.append(make(r, rng))
            train_roles.append(role_of[r["role"]])
    rng2 = random.Random(99)
    held, held_roles = [], []
    for i, r in enumerate(records):
        if i % 7:
            continue
        for _ in range(40):
            held.append(make(r, rng2))
            held_roles.append(role_of[r["role"]])
    torch.save({"ids": torch.tensor(train), "roles": torch.tensor(train_roles)},
               OUT / "pack_cond_train.pt")
    torch.save({"ids": torch.tensor(held), "roles": torch.tensor(held_roles)},
               OUT / "pack_cond_heldout.pt")
    print(f"roles={len(roles)} train={len(train)} heldout={len(held)}")


if __name__ == "__main__":
    main()
