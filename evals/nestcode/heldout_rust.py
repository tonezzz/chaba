#!/usr/bin/env python3
"""NestCode held-out RUST test scorer (card
nestcode-p0-followup-reps-ref-tests, follow-up to OPS-3663 python
heldout_tests.py).

The self-grade problem for rust-tasks: run_eval's `cargo test` runs
the #[cfg(test)] module the MODEL wrote — self-consistency only
(rust-h-file-id-ref broke on ALL arms because model tests embedded
YAML-in-Rust-string escapes that rustc rejects). This scorer builds a
per-task held-out `#[cfg(test)] mod heldout_ref` suite ONCE, validates
it against a hand-written gold lib.rs (heldout-rust/<task>.gold.rs),
then re-verifies each results row's stage-2 code with the model's own
test module STRIPPED and the held-out module appended.

Pipeline:
  synth     — gemini writes heldout-rust/<task_key>.rs (cached)
  validate  — gold lib + heldout module -> cargo test on --rust-host;
              retries synthesis with the compiler tail on failure
  score     — results-*.jsonl rows -> strip cfg(test), append heldout,
              remote cargo test -> heldout_ok per row

Usage:
  python3 heldout_rust.py synth --litellm http://100.102.134.91:4000 \
      --model gemini-3.5-flash-lite-free
  python3 heldout_rust.py validate --rust-host tony-dell
  python3 heldout_rust.py score results-rust-p1-gemini-reps3.jsonl \
      --rust-host tony-dell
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
import run_eval  # noqa: E402
from run_eval import litellm_generate  # noqa: E402

EVAL_DIR = os.path.dirname(os.path.abspath(__file__))
HELDOUT_DIR = os.path.join(EVAL_DIR, "heldout-rust")
SCRATCH = os.path.join(EVAL_DIR, "scratch")
TASKS = os.path.join(EVAL_DIR, "rust-tasks.jsonl")

SYNTH_TEMPLATE = """You are writing HELD-OUT Rust unit tests for a code-generation eval.

Task spec the model was given:
{prompt}

Reference implementation (known-correct — context only; tests must
verify the SPEC contract, not this code's internals):
{gold}

Write a `#[cfg(test)]` module named `heldout_ref` containing #[test]
fns that verify EVERY behavior and edge case in the contract.
Rules:
- The code under test is the crate root (src/lib.rs); the module is
  appended to it, so `use super::*;` reaches the public functions.
- Crates available by path: serde_yaml, serde_json, regex, chrono,
  serde (with derive). std is always available.
- For file-system tests use std::env::temp_dir() + fs::write with
  unique names (pid + counter), and remove files afterwards.
- Cover every contract bullet and every listed test case, plus edge
  cases implied by the contract (empty inputs, wrong YAML types,
  boundary lengths, ordering).
- Only call the public functions named in the spec — never private
  helpers, never assume extra public items exist.
- String literals in Rust: escape backslashes and quotes correctly —
  YAML/regex test data regularly contains both.
- Output ONLY one fenced ```rust block containing the complete module
  — no prose, no other blocks."""

FIX_TEMPLATE = """Your previous held-out test module FAILED `cargo test` against
the known-correct reference implementation. Compiler/test output:

{error}

Previous module:
```rust
{code}
```

Fix the module so it compiles and passes against the reference. Same
rules as before: one fenced ```rust block, `#[cfg(test)] mod
heldout_ref`, `use super::*;`, only spec'd public functions.
Output ONLY the corrected module."""

CFG_TEST_LINE = re.compile(r"^\s*#\s*\[\s*cfg\s*\(\s*test", re.M)


def load_tasks() -> dict[str, dict]:
    out = {}
    with open(TASKS) as fh:
        for line in fh:
            rec = json.loads(line)
            out[rec["task_key"]] = rec
    return out


def gold_path(task_key: str) -> str:
    return os.path.join(HELDOUT_DIR, f"{task_key}.gold.rs")


def test_path(task_key: str) -> str:
    return os.path.join(HELDOUT_DIR, f"{task_key}.rs")


def first_rust_block(raw: str) -> str:
    m = re.search(r"```rust\s*\n(.*?)```", raw or "", flags=re.S)
    if m:
        return m.group(1)
    m = re.search(r"```[^\n]*\n(.*?)```", raw or "", flags=re.S)
    return m.group(1) if m else (raw or "")


def litellm_text(base: str, model: str, prompt: str,
                 max_tokens: int = 8192) -> str:
    for attempt in range(4):
        try:
            text, _u = litellm_generate(
                base, model, prompt, max_tokens=max_tokens)
            return text
        except ConnectionResetError:
            if attempt == 3:
                raise
            time.sleep(20 * (attempt + 1))


# ---------- remote cargo ----------

def remote_test(host: str, rdir: str, target: str,
                lib_rs: str, timeout: int = 600) -> dict:
    """Write lib_rs to the remote crate and run `cargo test --lib`."""
    stage = os.path.join(SCRATCH, "ho-rust-stage")
    os.makedirs(os.path.join(stage, "src"), exist_ok=True)
    run_eval._rust_remote_setup(host, rdir, target)
    lib_path = os.path.join(stage, "src", "lib.rs")
    with open(lib_path, "w") as fh:
        fh.write(lib_rs)
    run_eval._rsync(host, lib_path, f"{host}:{rdir}/src/lib.rs")
    cargo = "$HOME/.cargo/bin/cargo"
    p = run_eval._ssh(
        host,
        f"cd {rdir} && CARGO_TARGET_DIR={target} "
        f"{cargo} test --lib --quiet 2>&1",
        timeout=timeout)
    out = p.stdout + (p.stderr or "")
    lines = [l for l in out.strip().splitlines()
             if "Authorized access" not in l
             and "monitored and reported" not in l]
    text = "\n".join(lines)
    ok = p.returncode == 0
    compile_err = re.search(r"error(\[|:)", text) is not None
    test_fail = "FAILED" in text or "failures:" in text
    if ok:
        check = "cargo_test"
    elif compile_err:
        check = "cargo_check_fail"
    elif test_fail:
        check = "cargo_test_fail"
    else:
        check = "cargo_error"
    return {"ok": ok, "check": check,
            "detail": "\n".join(lines[-25:])[:3000],
            "raw_tail": "\n".join(lines[-60:])[:6000]}


# ---------- synth / validate ----------

def synth_one(task_key: str, rec: dict, gen, model: str,
              attempts: int = 3) -> tuple[str | None, str]:
    """Generate + gold-validate a held-out module. Returns
    (module_src or None, status_note)."""
    gold = open(gold_path(task_key)).read()
    prompt = (rec.get("prompt") or "")[:6000]
    base_prompt = SYNTH_TEMPLATE.format(prompt=prompt, gold=gold)
    code = ""
    last_err = ""
    for att in range(attempts):
        if att == 0:
            raw = gen(model, base_prompt)
        else:
            raw = gen(model, FIX_TEMPLATE.format(
                error=last_err[-3000:], code=code[-12000:]))
        code = first_rust_block(raw)
        if not code.strip():
            last_err = "empty output"
            continue
        module = "\n" + code.strip() + "\n"
        lib = gold + module
        res = remote_test(*CUR_REMOTE, lib_rs=lib, timeout=600) \
            if CUR_REMOTE else {"ok": False, "check": "no_remote",
                                "raw_tail": "", "detail": ""}
        if res["ok"]:
            return module, f"ok attempt={att + 1}"
        last_err = res.get("raw_tail") or res.get("detail") or ""
    return None, f"synth_fail after {attempts}: {last_err[-200:]}"


CUR_REMOTE: tuple[str, str, str] | None = None


def cmd_synth(args) -> None:
    tasks = load_tasks()
    os.makedirs(HELDOUT_DIR, exist_ok=True)

    def gen(model, prompt):
        return litellm_text(args.litellm, model, prompt)

    global CUR_REMOTE
    if args.rust_host:
        CUR_REMOTE = (args.rust_host,
                      os.path.expanduser(args.rust_dir),
                      os.path.expanduser(args.rust_target))
    only = set(args.tasks.split(",")) if args.tasks else None
    for tk, rec in tasks.items():
        if only and tk not in only:
            continue
        tp = test_path(tk)
        if os.path.exists(tp) and os.path.getsize(tp) > 0 \
                and not args.force:
            print(f"[skip] {tk} (cached)")
            continue
        module, note = synth_one(tk, rec, gen, args.model,
                                 attempts=args.attempts)
        if module:
            with open(tp, "w") as fh:
                fh.write(module)
            print(f"[synth] {tk}: {note} -> {tp}")
        else:
            print(f"[synth] {tk}: {note}", file=sys.stderr)


def cmd_validate(args) -> None:
    """Re-validate existing heldout modules against the gold lib."""
    tasks = load_tasks()
    remote = (args.rust_host, os.path.expanduser(args.rust_dir),
              os.path.expanduser(args.rust_target))
    for tk in tasks:
        tp = test_path(tk)
        if not os.path.exists(tp):
            print(f"[validate] {tk}: NO MODULE")
            continue
        gold = open(gold_path(tk)).read()
        module = open(tp).read()
        res = remote_test(*remote, lib_rs=gold + "\n" + module)
        status = "PASS" if res["ok"] else f"FAIL ({res['check']})"
        print(f"[validate] {tk}: {status}")
        if not res["ok"]:
            print("   " + (res.get("raw_tail") or "")[-400:].replace(
                "\n", "\n   "))


# ---------- score ----------

def strip_cfg_test(code: str) -> tuple[str, int]:
    """Remove the model's #[cfg(test)] module(s). Strategy: truncate at
    the first cfg(test) attribute line — the stage-2 contract places
    tests last in lib.rs. Returns (impl_code, stripped_bytes)."""
    m = CFG_TEST_LINE.search(code)
    if not m:
        return code, 0
    return code[:m.start()], m.end() - m.start()


def score_file(path: str, tasks: dict, remote,
               only_ok_selftest: bool = False) -> tuple[str, list]:
    rows = []
    with open(path) as fh:
        for line in fh:
            row = json.loads(line)
            rows.append(row)

    # group identical (task_key, stage2_raw-hash) to avoid re-testing
    # duplicate raws? rows differ per rep — keep per-row verdicts.
    out_rows = []
    cache: dict[str, dict] = {}
    for row in rows:
        tk = row.get("task_key")
        raw = row.get("stage2_raw")
        if not raw or tk not in tasks:
            row["heldout_ok"] = None
            row["heldout_note"] = "no stage2_raw or unknown task"
            out_rows.append(row)
            continue
        tp = test_path(tk)
        if not os.path.exists(tp):
            row["heldout_ok"] = None
            row["heldout_note"] = "no heldout module for task"
            out_rows.append(row)
            continue
        # extract rust block from raw stage-2 output
        blocks = run_eval.code_blocks(raw, "rust")
        impl = blocks[0] if blocks else raw
        impl_stripped, _n = strip_cfg_test(impl)
        module = open(tp).read()
        lib = impl_stripped.rstrip() + "\n\n" + module
        key = str(hash(lib))
        if key not in cache:
            cache[key] = remote_test(*remote, lib_rs=lib, timeout=600)
            cache[key]["_n"] = len(cache)
        res = cache[key]
        row["heldout_check"] = res["check"]
        row["heldout_ok"] = res["ok"]
        if not res["ok"]:
            row["heldout_detail"] = (res.get("raw_tail")
                                     or res.get("detail") or "")[-400:]
        out_rows.append(row)
        print(f"  {tk} arm={row.get('arm')} rep={row.get('rep')}: "
              f"heldout={res['ok']} ({res['check']})", flush=True)

    stem, ext = os.path.splitext(path)
    out_path = f"{stem}-heldout{ext}"
    with open(out_path, "w") as out:
        for r in out_rows:
            out.write(json.dumps(r, ensure_ascii=False) + "\n")
    return out_path, out_rows


def cmd_score(args) -> None:
    tasks = load_tasks()
    remote = (args.rust_host, os.path.expanduser(args.rust_dir),
              os.path.expanduser(args.rust_target))
    for path in args.results:
        out_path, rows = score_file(path, tasks, remote)
        ho = [r["heldout_ok"] for r in rows
              if r.get("heldout_ok") is not None]
        self_ok = sum(1 for r in rows
                      if (r.get("verify") or {}).get("ok"))
        print(f"{os.path.basename(path)}: n={len(rows)} "
              f"heldout={sum(ho)}/{len(ho)} self_cargo={self_ok}/{len(rows)}"
              f" -> {out_path}")


def main() -> None:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)

    ps = sub.add_parser("synth")
    ps.add_argument("--litellm",
                    default=os.environ.get(
                        "NESTCODE_LITELLM", "http://100.102.134.91:4000"))
    ps.add_argument("--model", default="gemini-3.5-flash-lite-free")
    ps.add_argument("--tasks", default=None,
                    help="comma list; default all")
    ps.add_argument("--attempts", type=int, default=3)
    ps.add_argument("--force", action="store_true")
    ps.add_argument("--rust-host", default="tony-dell",
                    help="gold-validate during synth; empty = skip")
    ps.add_argument("--rust-dir", default="~/nestcode-eval-gold/crate")
    ps.add_argument("--rust-target", default="~/nestcode-eval-gold/target")
    ps.set_defaults(fn=cmd_synth)

    pv = sub.add_parser("validate")
    pv.add_argument("--rust-host", default="tony-dell")
    pv.add_argument("--rust-dir", default="~/nestcode-eval-gold/crate")
    pv.add_argument("--rust-target", default="~/nestcode-eval-gold/target")
    pv.set_defaults(fn=cmd_validate)

    pr = sub.add_parser("score")
    pr.add_argument("results", nargs="+")
    pr.add_argument("--rust-host", default="tony-dell")
    pr.add_argument("--rust-dir", default="~/nestcode-eval/crate")
    pr.add_argument("--rust-target", default="~/nestcode-eval/target")
    pr.set_defaults(fn=cmd_score)

    args = ap.parse_args()
    args.fn(args)


if __name__ == "__main__":
    main()
