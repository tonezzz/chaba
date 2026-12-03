#!/usr/bin/env python3
"""Run the pre-registered extended fixed-recipe tokenizer training.

Thin wrapper: reuses train_tokenizer_fixed.main() with only the update budget
changed (configs/ncm-v2-ext.yaml), writing to a separate checkpoint directory
and packet. No other recipe constant is touched.
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

import train_tokenizer_fixed as f  # noqa: E402

f.CFG_PATH = ROOT / "configs/ncm-v2-ext.yaml"
f.OUT = ROOT / "runs/ncm-v2-ext"
f.PACKET = ROOT / "packet-util-ext"


def main():
    f.main()
    src = f.PACKET / "results.json"
    dst = f.PACKET / "train-results.json"
    if src.exists() and not dst.exists():
        src.rename(dst)
        print(f"training details -> {dst}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
