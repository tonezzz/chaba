#!/usr/bin/env python3
"""Detached Stage 2 driver: full training + gated eval, persistent log.

Sets ATEN_CPU_CAPABILITY=default before torch import to avoid the host's
SIGILL on a dispatched CPU kernel. Writes packet-pack/results.json at end.
"""
import json
import os
import subprocess
import time
from pathlib import Path

os.environ["ATEN_CPU_CAPABILITY"] = "default"
os.environ["MKL_ENABLE_INSTRUCTIONS"] = "AVX2"

ROOT = Path(__file__).resolve().parent
PY = ROOT / ".venv" / "bin" / "python"
RUNS = ROOT / "runs" / "ncm-pack"
PACKET = ROOT / "packet-pack"
CFG = ROOT / "configs" / "ncm-pack.yaml"
LOG = Path("/tmp/opencode/ncm-pack-stage2.log")

import run_trained_ncm_pack as pack  # noqa: E402  (gates + gen_eval)


def main():
    pre = json.loads((PACKET / "pre-registration.json").read_text(
        encoding="utf-8"))
    LOG.parent.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    with LOG.open("a", encoding="utf-8") as log:
        log.write(f"\n=== Stage 2 start {time.strftime('%Y-%m-%d %H:%M:%S')} ===\n")
        log.flush()
        r = subprocess.run(
            [str(PY), "-u", "-m", "ncmthai.train_generator",
             "--config", str(CFG), "--device", "cpu"],
            cwd=ROOT, stdout=log, stderr=subprocess.STDOUT, timeout=14400)
        log.write(f"=== training rc={r.returncode} ===\n")
        log.flush()
        if r.returncode:
            raise SystemExit(f"training failed, see {LOG}")
    sec = round(time.time() - t0, 1)
    tail = LOG.read_text(encoding="utf-8").strip().splitlines()[-12:]
    gen = pack.gen_eval(CFG)
    gate2 = gen["produce_rate"] >= pack.GATES["stage2_produce_rate_min"]
    result = {
        "experiment": pre["experiment"], "card": "OPS-1325",
        "pre_registration": pre, "config": str(CFG),
        "stage1": {"recon_acc": 0.83758, "recon_ce": 0.5867,
                   "gate_pass": True},
        "stage2": {"seconds": sec, "log": str(LOG), "tail": tail,
                   "eval": gen, "gate_pass": gate2},
        "config_fix": "vocab_size length 12 -> 11; ATEN_CPU_CAPABILITY=default",
        "verdict": "watch" if gate2 else "stop",
        "note": "gates test learning on synthetic pack variants, not "
                "runnable packs; no paid spend/GPU",
    }
    (PACKET / "results.json").write_text(
        json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"PACK Stage2 done: produce_rate={gen['produce_rate']} "
          f"gate={gate2} verdict={result['verdict']} -> {PACKET}", flush=True)


if __name__ == "__main__":
    main()
