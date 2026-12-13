#!/usr/bin/env python3
"""NEW pre-registered experiment: Stage 2 generator on the frozen v2 tokenizer.

Gates declared BEFORE training:
  1. generator training loss decreases from the first logged value to the last;
  2. eval_sudoku wellformed rate >= 0.05 on 100 held-out boards.
Failure of either -> stop, no retuning. CPU only, no paid spend, no GPU.
"""
from __future__ import annotations

import json
import re
import shutil
from pathlib import Path

from omegaconf import OmegaConf

import run_trained_ncm as base

ROOT = base.ROOT
PY = base.PY
RUNS = ROOT / "runs" / "ncm-stage2"
PACKET = ROOT / "packet-stage2"
TOK_SRC = ROOT / "runs" / "ncm-v2" / "tokenizer.pt"

GATE = {"loss_must_decrease": True,
        "wellformed_min": 0.05,
        "n_eval": 100,
        "rule": "declared before training; failure -> stop, no retune"}
BUDGET = {"updates": 200, "batch": 64}

PRE_REG = {"experiment": "ncm-code-blocks-real-ncm-stage2-v1",
           "card": "OPS-1325", "status": "declared before training",
           "frozen_tokenizer": str(TOK_SRC),
           "budget": BUDGET, "gate": GATE,
           "rationale": "Stage 1 v2 passed reconstruction at 0.803; this "
                        "tests whether the level-parallel generator learns "
                        "on top of that frozen tokenizer at a CPU-sized budget",
           "paid_spend_usd": 0.0}


def main():
    PACKET.mkdir(parents=True, exist_ok=True)
    (PACKET / "pre-registration.json").write_text(
        json.dumps(PRE_REG, indent=2, sort_keys=True) + "\n",
        encoding="utf-8")
    print("pre-registration written ->", PACKET, flush=True)

    RUNS.mkdir(parents=True, exist_ok=True)
    shutil.copy2(TOK_SRC, RUNS / "tokenizer.pt")
    cfg = OmegaConf.load(ROOT / "configs" / "ncm-v2.yaml")
    g = cfg.training.generator
    g.updates, g.batch_size = BUDGET["updates"], BUDGET["batch"]
    g.log_every, g.save_every = 25, 50
    cfg.out.dir = str(RUNS)
    cfg_path = ROOT / "configs" / "ncm-stage2.yaml"
    OmegaConf.save(cfg, cfg_path)

    sec_gen, tail = base.sh(["ncmthai.train_generator", "--config",
                             str(cfg_path), "--device", "cpu"],
                            timeout=10800)
    losses = [float(m.group(1)) for line in tail
              for m in [re.search(r"loss=([0-9.]+)", line)] if m]
    loss_ok = bool(losses) and losses[-1] < losses[0]
    sec_eval, eval_tail = base.sh(
        ["ncmthai.eval_sudoku", "--config", str(cfg_path),
         "--ckpt", str(RUNS), "--n", str(GATE["n_eval"]), "--bs", "16",
         "--puzzles", "data-v2/sudoku/easy/puzzles.pickle",
         "--solutions", "data-v2/sudoku/easy/solutions.pickle"],
        timeout=3600)
    joined = " ".join(eval_tail)
    m = re.search(r"wellformed[^0-9]*([0-9.]+)", joined, re.I)
    wellformed = float(m.group(1)) if m else 0.0
    if not m:
        # eval script prints a summary line; capture raw output for evidence
        wellformed = 0.0
    passed = loss_ok and wellformed >= GATE["wellformed_min"]
    result = {"experiment": PRE_REG["experiment"], "card": "OPS-1325",
              "pre_registration": PRE_REG,
              "train_seconds": sec_gen, "eval_seconds": sec_eval,
              "train_tail": tail, "eval_tail": eval_tail,
              "losses_logged": losses, "loss_decreased": loss_ok,
              "wellformed_rate": wellformed, "gate_pass": passed,
              "verdict": "watch" if passed else "stop",
              "note": "first end-to-end trained NCM evidence; smoke budget"}
    (PACKET / "results.json").write_text(
        json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"Stage2: loss_decreased={loss_ok} wellformed={wellformed} "
          f"gate={'PASS' if passed else 'FAIL'} -> {PACKET}", flush=True)


if __name__ == "__main__":
    main()
