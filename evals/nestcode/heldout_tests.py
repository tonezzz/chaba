#!/usr/bin/env python3
"""NestCode held-out test scorer (OPS-3663).

The self-grade problem: run_eval's pytest check runs tests the model
wrote itself, so a lazy model flatters itself. This scorer synthesizes
held-out pytest tests ONCE per task_key — prompted with the corpus
record's prompt + reference_diff (the real merged implementation) —
then runs them against each results row's stage-2 generated code.

Tests are cached in ``heldout/<task_key>.py`` so multiple result arms
(direct/pct/model sweeps) reuse the same held-out suite — the metric
stays comparable across arms.

Usage:
  python3 heldout_tests.py results-python-litellm-gemini-fix3.jsonl \
      results-python-litellm-direct-fix3.jsonl \
      --backend litellm --model gemini-3.5-flash-lite \
      --corpus corpus/subset-coding-20261228.jsonl

Writes ``<stem>-heldout.jsonl`` next to each input.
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

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
EVAL_DIR = os.path.dirname(os.path.abspath(__file__))
HELDOUT_DIR = os.path.join(EVAL_DIR, "heldout")
SCRATCH = os.path.join(EVAL_DIR, "scratch")

TEST_TEMPLATE = """You are writing HELD-OUT verification tests for a code-generation eval.

Task the model was given:
{prompt}

Reference implementation (the real merged diff — added lines only):
{reference}

Write pytest tests that verify the REQUIRED BEHAVIOR of this task.
Rules:
- The generated solution will be provided as a single python module named `sol`.
  Tests MUST `import sol` (or `from sol import ...`) — never import repo paths.
- Test observable behavior described in the task, not internal helpers
  unless the task explicitly requires them.
- If the task is not meaningfully testable in isolation (ops chore,
  prose-only change), output a single test that asserts True with a
  comment explaining why — do NOT invent requirements.
- Output ONLY one fenced ```python block containing the test code.
"""

TOKEN_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*|\d+|[^\sA-Za-z0-9_]")


def first_code_block(raw: str, lang: str = "python") -> str:
    m = re.search(rf"```{lang}\s*\n(.*?)```", raw or "", flags=re.S)
    if m:
        return m.group(1)
    m = re.search(r"```[^\n]*\n(.*?)```", raw or "", flags=re.S)
    return m.group(1) if m else (raw or "")


def reference_code(diff_text: str) -> str:
    out = []
    for line in (diff_text or "").splitlines():
        if line.startswith("+++") or line.startswith("---"):
            continue
        if line.startswith("+"):
            out.append(line[1:])
    return "\n".join(out)


def load_corpus(corpus: str) -> dict[str, dict]:
    refs = {}
    paths = [corpus] if os.path.isfile(corpus) else [
        os.path.join(corpus, f) for f in sorted(os.listdir(corpus))
        if f.endswith(".jsonl")]
    for path in paths:
        with open(path) as fh:
            for line in fh:
                rec = json.loads(line)
                refs[rec["task_key"]] = rec
    return refs


def litellm_text(base: str, model: str, prompt: str,
                 max_tokens: int = 4096) -> str:
    """run_eval.litellm_generate wrapper: returns text only, with
    ConnectionReset retry (run_eval retries HTTPError but not resets)."""
    for attempt in range(4):
        try:
            text, _usage = litellm_generate(
                base, model, prompt, max_tokens=max_tokens)
            return text
        except ConnectionResetError as e:
            if attempt == 3:
                raise
            wait = 20 * (attempt + 1)
            print(f"[heldout] conn-reset retry {attempt + 1}: {wait}s",
                  file=sys.stderr)
            time.sleep(wait)


def ensure_tests(task_key: str, rec: dict, gen, model: str) -> str | None:
    """Return path to cached held-out test file, synthesizing if needed.
    Synthetic-corpus records carry ``heldout_tests`` directly — use them
    verbatim (they were verified against the reference at generation)."""
    os.makedirs(HELDOUT_DIR, exist_ok=True)
    path = os.path.join(HELDOUT_DIR, f"{task_key}.py")
    direct = rec.get("heldout_tests")
    if direct:
        with open(path, "w") as fh:
            fh.write(direct)
        return path
    if os.path.exists(path) and os.path.getsize(path) > 0:
        return path
    prompt = (rec.get("prompt") or "")[:6000]
    ref = reference_code(rec.get("reference_diff") or "")[:12000]
    if not ref.strip():
        # no reference — fall back to target_file name only
        ref = "(no reference diff available)"
    out = gen(model, TEST_TEMPLATE.format(prompt=prompt, reference=ref))
    code = first_code_block(out)
    if not code.strip():
        code = "def test_no_reference():\n    assert True\n"
    with open(path, "w") as fh:
        fh.write(code)
    return path


def run_heldout(sol_code: str, test_path: str) -> dict:
    """Write sol.py + copy tests, run pytest, return result dict."""
    os.makedirs(SCRATCH, exist_ok=True)
    wd = tempfile.mkdtemp(prefix="ho-", dir=SCRATCH)
    with open(os.path.join(wd, "sol.py"), "w") as fh:
        fh.write(sol_code)
    with open(os.path.join(wd, "test_heldout.py"), "w") as fh:
        fh.write(open(test_path).read())
    try:
        p = subprocess.run(
            [sys.executable, "-m", "pytest", "test_heldout.py",
             "-x", "-q", "--tb=no", "-p", "no:cacheprovider"],
            cwd=wd, capture_output=True, text=True, timeout=120)
        tail = (p.stdout + p.stderr).strip().splitlines()
        summary = tail[-1] if tail else ""
        ok = p.returncode == 0
        return {"heldout_check": "pytest", "heldout_ok": ok,
                "heldout_detail": summary[-300:]}
    except subprocess.TimeoutExpired:
        return {"heldout_check": "pytest", "heldout_ok": False,
                "heldout_detail": "timeout 120s"}


def score_file(path: str, refs: dict, gen, model: str) -> tuple[str, list]:
    rows = []
    with open(path) as fh:
        for line in fh:
            row = json.loads(line)
            rec = refs.get(row.get("task_key"))
            raw = row.get("stage2_raw")
            if not rec or not raw:
                row["heldout_ok"] = None
                row["heldout_note"] = "no stage2_raw or corpus record"
                rows.append(row)
                continue
            try:
                tpath = ensure_tests(row["task_key"], rec, gen, model)
                sol = first_code_block(raw)
                row.update(run_heldout(sol, tpath))
            except Exception as e:  # noqa: BLE001
                row["heldout_ok"] = None
                row["heldout_note"] = f"{type(e).__name__}: {e}"[:200]
            rows.append(row)
    stem, ext = os.path.splitext(path)
    out_path = f"{stem}-heldout{ext}"
    with open(out_path, "w") as out:
        for r in rows:
            out.write(json.dumps(r, ensure_ascii=False) + "\n")
    return out_path, rows


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("results", nargs="+")
    ap.add_argument("--corpus", default=os.path.join(EVAL_DIR, "corpus"))
    ap.add_argument("--backend", choices=["litellm"], default="litellm",
                    help="only litellm supported for test synthesis")
    ap.add_argument("--model", default="gemini-3.5-flash-lite")
    ap.add_argument("--litellm",
                    default=os.environ.get(
                        "NESTCODE_LITELLM",
                        "http://100.102.134.91:4000"))
    args = ap.parse_args()

    refs = load_corpus(args.corpus)
    print(f"[corpus] {len(refs)} records", file=sys.stderr)

    def gen(model, prompt):
        return litellm_text(args.litellm, model, prompt)

    for path in args.results:
        out_path, rows = score_file(path, refs, gen, args.model)
        ho = [r["heldout_ok"] for r in rows if r.get("heldout_ok") is not None]
        self_p = sum(1 for r in rows if (r.get("verify") or {}).get("ok"))
        print(f"{os.path.basename(path)}: n={len(rows)} "
              f"heldout={sum(ho)}/{len(ho)} self_pytest={self_p}/{len(rows)}"
              f" -> {out_path}")


if __name__ == "__main__":
    main()
