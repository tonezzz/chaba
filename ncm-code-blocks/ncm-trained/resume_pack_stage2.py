#!/usr/bin/env python3
"""Resume Stage 2 after a config-shape bug (fixed before training).

Stage 1 already passed its declared gate (recon 0.83758 >= 0.50). This trains
the generator with the corrected 11-head config and applies the second
pre-registered gate (produce-token rate >= 0.05 on 100 held-out variants).
"""
from __future__ import annotations

import json
from pathlib import Path

import run_trained_ncm as base
import run_trained_ncm_pack as pack

ROOT = base.ROOT
RUNS = ROOT / "runs" / "ncm-pack"
PACKET = ROOT / "packet-pack"
CFG = ROOT / "configs" / "ncm-pack.yaml"


def main():
    pre = json.loads((PACKET / "pre-registration.json").read_text(
        encoding="utf-8"))
    sec, tail = base.sh(["ncmthai.train_generator", "--config", str(CFG),
                         "--device", "cpu"], timeout=14400)
    gen = pack.gen_eval(CFG)
    gate2 = gen["produce_rate"] >= pack.GATES["stage2_produce_rate_min"]
    result = {
        "experiment": pre["experiment"], "card": "OPS-1325",
        "pre_registration": pre,
        "config": str(CFG),
        "stage1": {"recon_acc": 0.83758, "recon_ce": 0.5867,
                   "gate_pass": True,
                   "note": "measured with eval_recon.py on 200 held-out "
                           "pack variants after Stage 1 training"},
        "stage2": {"seconds": sec, "tail": tail, "eval": gen,
                   "gate_pass": gate2},
        "config_fix": "model.vocab_size length 12 -> 11 (query_level0=False "
                      "means level-0 has no head); fixed before Stage 2 "
                      "training, gates unchanged",
        "verdict": "watch" if gate2 else "stop",
        "note": "gates test learning on synthetic pack variants, not "
                "runnable packs; no paid spend/GPU",
    }
    (PACKET / "results.json").write_text(
        json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"PACK pipeline: stage2 produce_rate={gen['produce_rate']} "
          f"gate={gate2} verdict={result['verdict']} -> {PACKET}", flush=True)


if __name__ == "__main__":
    main()
