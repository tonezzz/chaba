#!/usr/bin/env python3
"""Synthetic self-contained coding-task corpus generator (OPS-3745).

The dispatch-derived corpus saturated the bench: only ~7/25 records are
behaviorally testable in isolation. This generates NEW records where
every task is self-contained by construction — a function-level Python
problem with a reference implementation and a pytest suite, both
emitted by a strong model and then *verified locally*: the reference
must pass its own tests or the record is discarded.

Record format (corpus/synth-*.jsonl) is run_eval-compatible:
  task_key, prompt, lang_hint=python, n_files=1,
  reference_impl, heldout_tests (used directly by heldout_tests.py —
  no synthesis call needed for these records).

Usage:
  python3 gen_synth_corpus.py --n 50 --model or-claude-haiku-5.5 \
      --out corpus/synth-20261230.jsonl
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from run_eval import litellm_generate  # noqa: E402

EVAL_DIR = os.path.dirname(os.path.abspath(__file__))
SCRATCH = os.path.join(EVAL_DIR, "scratch")

GEN_TEMPLATE = """Generate {n} self-contained Python coding tasks for an LLM eval.

Each task must be:
- Function-level, stdlib-only, deterministic (no I/O, no randomness,
  no network, no time dependence unless seeded).
- Self-contained: solvable from the prompt alone, no repo context.
- Accompanied by a correct reference implementation AND a pytest suite
  (>=3 tests, edge cases included) that imports the module as `sol`.

Difficulty mix: ~40% easy, ~40% medium, ~20% hard (algorithms, parsing,
state machines, edge-case traps).

Output ONLY a JSON array (no prose, no markdown fences) of objects:
{{"id": "synth-001", "title": "...",
  "prompt": "<full task spec the eval model will see — describe required
             function names, signatures, and behavior precisely>",
  "reference_impl": "<complete python code defining the required
             function(s)>",
  "tests": "<pytest code with `import sol` and >=3 test functions>"}}
"""


def extract_json_array(text: str) -> list | None:
    m = re.search(r"```(?:json)?\s*\n(\[.*?\])\s*```", text, flags=re.S)
    cand = m.group(1) if m else None
    if cand is None:
        i, j = text.find("["), text.rfind("]")
        if i >= 0 and j > i:
            cand = text[i:j + 1]
    if cand is None:
        return None
    try:
        data = json.loads(cand)
        return data if isinstance(data, list) else None
    except Exception:
        return None


def verify_task(impl: str, tests: str) -> tuple[bool, str]:
    """Reference must pass its own held-out tests."""
    os.makedirs(SCRATCH, exist_ok=True)
    wd = tempfile.mkdtemp(prefix="syn-", dir=SCRATCH)
    with open(os.path.join(wd, "sol.py"), "w") as fh:
        fh.write(impl)
    with open(os.path.join(wd, "test_heldout.py"), "w") as fh:
        fh.write(tests)
    try:
        p = subprocess.run(
            [sys.executable, "-m", "pytest", "test_heldout.py",
             "-x", "-q", "--tb=no", "-p", "no:cacheprovider"],
            cwd=wd, capture_output=True, text=True, timeout=60)
        tail = (p.stdout + p.stderr).strip().splitlines()
        return p.returncode == 0, (tail[-1] if tail else "")[:200]
    except subprocess.TimeoutExpired:
        return False, "timeout"


def gen_batch(gen, model: str, n: int) -> list:
    text, _usage = gen(model, GEN_TEMPLATE.format(n=n))
    return extract_json_array(text) or []


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=50, help="target verified tasks")
    ap.add_argument("--model", default="or-claude-haiku-5.5")
    ap.add_argument("--batch", type=int, default=10,
                    help="tasks requested per generation call")
    ap.add_argument("--litellm",
                    default=os.environ.get(
                        "NESTCODE_LITELLM",
                        "http://100.102.134.91:4000"))
    ap.add_argument("--out", required=True)
    ap.add_argument("--resume", action="store_true",
                    help="skip task_keys already in --out")
    args = ap.parse_args()

    def gen(model, prompt):
        return litellm_generate(args.litellm, model, prompt,
                                max_tokens=16000)

    seen = set()
    if args.resume and os.path.exists(args.out):
        with open(args.out) as fh:
            for line in fh:
                try:
                    seen.add(json.loads(line)["task_key"])
                except Exception:
                    pass

    out_rows = []
    attempts = 0
    max_attempts = args.n * 3
    while len(out_rows) < args.n and attempts < max_attempts:
        attempts += 1
        want = min(args.batch, args.n - len(out_rows) + 2)
        try:
            tasks = gen_batch(gen, args.model, want)
        except Exception as e:  # noqa: BLE001 — transient proxy errors
            print(f"[gen {attempts}] batch failed: {e}", file=sys.stderr)
            time.sleep(20)
            continue
        print(f"[gen {attempts}] batch returned {len(tasks)} tasks",
              file=sys.stderr)
        for t in tasks:
            if len(out_rows) >= args.n:
                break
            tid = str(t.get("id") or f"synth-{len(out_rows):03d}")
            prompt = (t.get("prompt") or "").strip()
            # key from prompt hash — models renumber synth-001.. every
            # batch, so id-based keys collide and stall generation
            import hashlib
            key = "synth-" + hashlib.sha1(prompt.encode()).hexdigest()[:8]
            if key in seen:
                continue
            impl = (t.get("reference_impl") or "").strip()
            tests = (t.get("tests") or "").strip()
            if len(prompt) < 80 or not impl or not tests:
                continue
            ok, detail = verify_task(impl, tests)
            if not ok:
                print(f"  [reject] {key}: {detail}", file=sys.stderr)
                continue
            rec = {
                "task_key": key,
                "card_id": None,
                "tier": "synthetic",
                "lang_hint": "python",
                "n_files": 1,
                "prompt": prompt,
                "reference_impl": impl,
                "heldout_tests": tests,
                "gen_model": args.model,
            }
            out_rows.append(rec)
            seen.add(key)
            print(f"  [keep] {key} ({len(out_rows)}/{args.n})",
                  file=sys.stderr)
            # append immediately — resumable
            with open(args.out, "a") as fh:
                fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
        time.sleep(1)

    print(f"[+] {len(out_rows)} verified tasks -> {args.out}",
          file=sys.stderr)


if __name__ == "__main__":
    main()
