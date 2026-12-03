#!/usr/bin/env python3
"""NEW pre-registered experiment: budget-matched Stage 1 NCM tokenizer.

Rationale (declared before the run): the v1 smoke run used 120 updates /
batch 32 / 3k boards and reached recon 0.297, below the 0.50 gate. The
tracked ncm-thai record used 250 updates / batch 64 / 12k boards and reached
~96% reconstruction with the SAME tokenizer config. This run tests whether
the v1 failure was budget-bound. It is a new experiment, not a retune: the
gate floor stays 0.50 and is declared here before training starts.

CPU only, no paid spend, no GPU. Generator is out of scope for this run.
"""
from __future__ import annotations

import json
import subprocess
import time
from pathlib import Path

from omegaconf import OmegaConf

import run_trained_ncm as base  # PY, ROOT, sh()

ROOT = base.ROOT
PY = base.PY
DATA = ROOT / "data-v2"
RUNS = ROOT / "runs" / "ncm-v2"
PACKET = ROOT / "packet-v2"

GATE = {"recon_acc_min": 0.50,
        "target_from_tracked_history": 0.90,
        "rule": "if recon_acc < 0.50 -> stop; do not tune the gate"}
BUDGET = {"updates": 250, "batch": 64, "boards": 12000, "heldout": 200}
PRE_REG = {
    "experiment": "ncm-code-blocks-real-ncm-stage1-v2",
    "card": "OPS-1325",
    "status": "declared before training",
    "rationale": "v1 smoke failed at 120 updates/bs32/3k boards; tracked "
                 "history used 250/64/12k with the same tokenizer config",
    "gate": GATE, "budget": BUDGET,
    "config_source": "configs/sudoku-micro.yaml (tokenizer identical to toy)",
    "paid_spend_usd": 0.0,
}


def main():
    PACKET.mkdir(parents=True, exist_ok=True)
    (PACKET / "pre-registration.json").write_text(
        json.dumps(PRE_REG, indent=2, sort_keys=True) + "\n",
        encoding="utf-8")  # written BEFORE any training
    print("pre-registration written ->", PACKET, flush=True)

    (DATA / "sudoku" / "easy").mkdir(parents=True, exist_ok=True)
    RUNS.mkdir(parents=True, exist_ok=True)
    cfg = OmegaConf.load(ROOT / "configs" / "sudoku-micro.yaml")
    t = cfg.training.tokenizer
    t.updates, t.batch_size = BUDGET["updates"], BUDGET["batch"]
    t.log_every, t.save_every = 50, 50
    cfg.out.dir = str(RUNS)
    cfg_path = ROOT / "configs" / "ncm-v2.yaml"
    OmegaConf.save(cfg, cfg_path)

    sec_data, _ = base.sh(["ncmthai.sudoku_data", "--n",
                           str(BUDGET["boards"]), "--clues", "40",
                           "--out", str(DATA / "sudoku_train.pt")])
    code = ("import pickle,sys; sys.path.insert(0,'.'); "
            "from ncmthai.sudoku_data import make_dataset; "
            f"d=make_dataset({BUDGET['heldout']},40,1); "
            "pickle.dump(d['prefixes'].tolist(),open('data-v2/sudoku/easy/puzzles.pickle','wb')); "
            "pickle.dump(d['ids'].tolist(),open('data-v2/sudoku/easy/solutions.pickle','wb'))")
    r = subprocess.run([str(PY), "-c", code], cwd=ROOT,
                       capture_output=True, text=True, timeout=900)
    if r.returncode:
        raise SystemExit(f"heldout prep failed: {r.stderr[:400]}")

    sec_tok, tail = base.sh(["ncmthai.train_tokenizer", "--config",
                             str(cfg_path), "--device", "cpu"],
                            timeout=7200)
    r = subprocess.run([str(PY), "eval_recon.py", "--config", str(cfg_path),
                        "--ckpt", str(RUNS),
                        "--data", str(DATA / "sudoku_train.pt")],
                       cwd=ROOT, capture_output=True, text=True, timeout=1800)
    if r.returncode:
        raise SystemExit(f"eval failed: {r.stderr[:400]}")
    line = next((l for l in r.stdout.splitlines()
                 if l.startswith("RECON_RESULT ")), "")
    if not line:
        raise SystemExit(f"no RECON_RESULT in eval stdout: {r.stdout[-500:]}")
    m = json.loads(line.split(" ", 1)[1])
    passed = m["recon_acc"] >= GATE["recon_acc_min"]
    result = {"experiment": PRE_REG["experiment"], "card": "OPS-1325",
              "pre_registration": PRE_REG, "train_seconds": sec_tok,
              "data_seconds": sec_data, "train_tail": tail,
              "recon": m, "gate_pass": passed,
              "verdict": "watch" if passed else "stop",
              "note": ("budget-matched Stage 1; generator not trained in "
                       "this experiment")}
    (PACKET / "results.json").write_text(
        json.dumps(result, indent=2, sort_keys=True) + "\n",
        encoding="utf-8")
    print(f"NCM v2: recon={m['recon_acc']} gate={m['recon_ce']} "
          f"{'PASS' if passed else 'FAIL'} -> {PACKET}", flush=True)


if __name__ == "__main__":
    main()
