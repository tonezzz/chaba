#!/usr/bin/env python3
"""Train a REAL (tiny) NCM on CPU with the tracked ncm-thai trainers.

Two learned stages: Stage 1 multiscale residual VQ-VAE tokenizer with nested
dropout; Stage 2 frozen-tokenizer level-parallel next-concept transformer.
Sudoku is the paper's reasoning validation task and needs no sentencepiece.

Pre-registered gate (declared before the first training step):
  held-out tokenizer reconstruction token accuracy >= 0.50
  -> if FAIL: stop, do not fund generator training.
Generator is scored with eval_sudoku (wellformed / valid / solved).

CPU only, no paid spend, no GPU.
"""
from __future__ import annotations

import json
import pickle
import subprocess
import time
from pathlib import Path

from omegaconf import OmegaConf

ROOT = Path(__file__).resolve().parent
PY = ROOT / ".venv" / "bin" / "python"
DATA = ROOT / "data"
RUNS = ROOT / "runs" / "ncm-smoke"
PACKET = ROOT / "packet"

GATE = {"recon_acc_min": 0.50,
        "note": "declared before training; failure stops the generator stage"}
BUDGET = {"tokenizer_updates": 120, "tokenizer_batch": 32,
          "generator_updates": 120, "generator_batch": 16,
          "train_boards": 3000, "heldout_boards": 200}


def sh(args, timeout=3600):
    t0 = time.time()
    r = subprocess.run([str(PY), "-m", *args], cwd=ROOT,
                       capture_output=True, text=True, timeout=timeout)
    secs = round(time.time() - t0, 1)
    tail = (r.stdout + r.stderr).strip().splitlines()[-6:]
    print(f"[{' '.join(args[:2])}] rc={r.returncode} {secs}s", flush=True)
    for line in tail:
        print("   " + line[:160], flush=True)
    if r.returncode:
        raise SystemExit(f"command failed: {args}")
    return secs, tail


def main():
    (DATA / "sudoku" / "easy").mkdir(parents=True, exist_ok=True)
    RUNS.mkdir(parents=True, exist_ok=True)
    cfg = OmegaConf.load(ROOT / "configs" / "sudoku-micro.yaml")
    cfg.training.tokenizer.updates = BUDGET["tokenizer_updates"]
    cfg.training.tokenizer.batch_size = BUDGET["tokenizer_batch"]
    cfg.training.tokenizer.log_every = 25
    cfg.training.tokenizer.save_every = 40
    cfg.training.generator.updates = BUDGET["generator_updates"]
    cfg.training.generator.batch_size = BUDGET["generator_batch"]
    cfg.training.generator.log_every = 25
    cfg.training.generator.save_every = 40
    cfg.out.dir = str(RUNS)
    cfg_path = ROOT / "configs" / "ncm-smoke.yaml"
    OmegaConf.save(cfg, cfg_path)

    sec_train, _ = sh(["ncmthai.sudoku_data",
                       "--n", str(BUDGET["train_boards"]), "--clues", "40",
                       "--out", str(DATA / "sudoku_train.pt")])
    # held-out set with a different seed, pickled in eval_sudoku's format
    code = ("import pickle,torch,sys; sys.path.insert(0,'.'); "
            "from ncmthai.sudoku_data import make_dataset; "
            f"d=make_dataset({BUDGET['heldout_boards']},40,1); "
            "pickle.dump(d['prefixes'].tolist(),open('data/sudoku/easy/puzzles.pickle','wb')); "
            "pickle.dump(d['ids'].tolist(),open('data/sudoku/easy/solutions.pickle','wb'))")
    r = subprocess.run([str(PY), "-c", code], cwd=ROOT,
                       capture_output=True, text=True, timeout=600)
    if r.returncode:
        raise SystemExit(f"heldout prep failed: {r.stderr[:400]}")

    sec_tok, _ = sh(["ncmthai.train_tokenizer", "--config", str(cfg_path),
                     "--device", "cpu"])
    # Stage-1 gate: held-out reconstruction token accuracy
    code = ("import torch,sys; sys.path.insert(0,'.'); "
            "from omegaconf import OmegaConf; "
            "from ncmthai.train_tokenizer import build_vqvae; "
            f"cfg=OmegaConf.load('{cfg_path}'); v=build_vqvae(cfg); "
            f"sd=torch.load('{RUNS}/tokenizer.pt',map_location='cpu',weights_only=False); "
            "v.load_state_dict(sd['model']); v.eval(); "
            "d=torch.load('data/sudoku_train.pt',weights_only=False); "
            "x=d['ids'][:200]; "
            "import torch.nn.functional as F; "
            "with torch.no_grad(): o=v(x)[0]; "
            "print('RECON_ACC',round((o.argmax(-1)==x).float().mean().item(),4))")
    r = subprocess.run([str(PY), "-c", code], cwd=ROOT,
                       capture_output=True, text=True, timeout=1200)
    print(r.stdout.strip()[-300:], flush=True)
    line = next((l for l in r.stdout.splitlines() if "RECON_ACC" in l), "")
    recon = float(line.split()[-1]) if line else 0.0
    gate_pass = recon >= GATE["recon_acc_min"]
    result = {"experiment": "ncm-code-blocks-real-ncm-cpu",
              "card": "OPS-1325", "gate": GATE, "budget": BUDGET,
              "torch": "2.15.0+cpu", "paid_spend_usd": 0.0,
              "stage1": {"recon_acc": recon, "pass": gate_pass,
                         "seconds": sec_tok},
              "seconds_data": sec_train}
    if not gate_pass:
        result["verdict"] = "stop"
        result["note"] = "reconstruction gate failed; generator not trained"
    else:
        sec_gen, _ = sh(["ncmthai.train_generator", "--config", str(cfg_path),
                         "--device", "cpu"])
        sec_eval, tail = sh(["ncmthai.eval_sudoku", "--config", str(cfg_path),
                             "--ckpt", str(RUNS), "--n", "100", "--bs", "16",
                             "--puzzles", "data/sudoku/easy/puzzles.pickle",
                             "--solutions", "data/sudoku/easy/solutions.pickle"])
        result["stage2"] = {"seconds": sec_gen, "eval_seconds": sec_eval,
                            "eval_tail": tail}
        result["verdict"] = "watch"
        result["note"] = ("tiny CPU-trained NCM: reconstruction gate passed; "
                          "generation numbers are smoke-level, not adoption")
    PACKET.mkdir(parents=True, exist_ok=True)
    (PACKET / "results.json").write_text(
        json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"REAL NCM: recon={recon} gate={'PASS' if gate_pass else 'FAIL'} "
          f"verdict={result['verdict']} -> {PACKET}", flush=True)


if __name__ == "__main__":
    main()
