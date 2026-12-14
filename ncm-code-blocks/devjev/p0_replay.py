#!/usr/bin/env python3
"""P0 replay dry-check wrapper (provider-free).

Pins the corpus that structure_content reads to the synced copy of the
chaba pack corpus, then runs composition_lane's recorded-output replay
(--from-live): zero provider calls.
"""
from pathlib import Path

import structure_content as sc

sc.PACKS = Path("/home/tony/ncm-code-blocks/corpus-chaba-packs")

import composition_lane as cl  # noqa: E402

if __name__ == "__main__":
    cl.main()
