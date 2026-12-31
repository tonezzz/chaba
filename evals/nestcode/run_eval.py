#!/usr/bin/env python3
"""NestCode two-stage eval harness (OPS-3566, feeds OPS-3522).

Per corpus record (evals/nestcode/corpus/pairs-*.jsonl or a task file):
  stage-1: prompt/spec -> JSON {pseudocode, tests[]}   (small model)
  stage-2: pseudocode+tests+lang -> implementation code (larger model)
  verify:  write scratch project, run real checks (pytest / cargo test)

Arms (OPS-3522 P0 ablation, card nestcode-pseudocode-rust-eval):
  direct   stage-2 model on spec -> code+tests           (baseline)
  pc       stage-1 -> {pseudocode} only -> stage-2      (ablation)
  pct      stage-1 -> {pseudocode, tests[]} -> stage-2   (full hypothesis)

Compile-fix loop (--fix-iters N, default 3): when verify fails, the
stage-2 model gets the compiler/test tail back and must re-emit the
full artifact; iterations are counted — the metric the card cares
about is fix-iters-to-green, not just first-pass.

Rust verification can run on a remote cargo host (--rust-host,
--rust-dir): the crate (Cargo.toml + src/lib.rs) is rsync'd to a
persistent dir and `cargo test` runs there with a shared
CARGO_TARGET_DIR so deps compile once. Needed because idc03/mn01 have
no toolchain; tony-dell does (cargo 1.99.1, warm registry).

Usage:
  python3 run_eval.py --limit 5 \
      --stage1-model qwen3:0.6b --stage2-model qwen3:14b --lang python
  python3 run_eval.py --backend litellm --limit 5 \
      --stage1-model gemini-3.5-flash-lite-free \
      --stage2-model or-free-nemotron-35 --lang python
  python3 run_eval.py --lang rust --arms direct,pc,pct \
      --corpus evals/nestcode/rust-tasks.jsonl \
      --stage1-model llama3.2:3b --ollama http://tony-omen:11434 \
      --stage2-backend litellm --stage2-model gemini-3.5-flash-lite-free \
      --rust-host tony-dell --fix-iters 3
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
import urllib.request

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DEFAULT_CORPUS = os.path.join(REPO, "evals/nestcode/corpus")
SCRATCH = os.path.join(REPO, "evals/nestcode/scratch")
PROMPT_CAP = 6000

STAGE1_TEMPLATE = """You are stage 1 of a two-stage code generator. Given the task below,
produce a JSON object with exactly two keys:
  "pseudocode": a language-agnostic step-by-step algorithm (bullet lines ok)
  "tests": a list of concrete test cases as short descriptions or asserts

Task:
{prompt}

Output ONLY the JSON object, no prose, no markdown fences."""

STAGE1_PC_TEMPLATE = """You are stage 1 of a two-stage code generator. Given the task below,
produce a JSON object with exactly one key:
  "pseudocode": a language-agnostic step-by-step algorithm (bullet lines ok)

Task:
{prompt}

Output ONLY the JSON object, no prose, no markdown fences."""

STAGE2_PY = """You are stage 2 of a two-stage code generator. Convert the pseudocode
and tests into working Python.

Pseudocode:
{pseudocode}

Tests to satisfy:
{tests}

Original task (context only):
{prompt}

Output TWO fenced code blocks and nothing else:
```python
# solution.py — complete, runnable module
```
```python
# test_solution.py — pytest tests importing the solution module
```"""

STAGE2_RS = """You are stage 2 of a two-stage code generator. Convert the pseudocode
and tests into working Rust.

Pseudocode:
{pseudocode}

Tests to satisfy:
{tests}

Original task (context only):
{prompt}

Output ONE fenced rust code block and nothing else — a complete lib.rs
including `#[cfg(test)] mod tests` with the tests as #[test] fns:
```rust
// src/lib.rs
```"""

STAGE2_PY_PC = """You are stage 2 of a two-stage code generator. Convert the pseudocode
into working Python.

Pseudocode:
{pseudocode}

Original task (context only):
{prompt}

Output TWO fenced code blocks and nothing else:
```python
# solution.py — complete, runnable module
```
```python
# test_solution.py — pytest tests importing the solution module
```"""

STAGE2_RS_PC = """You are stage 2 of a two-stage code generator. Convert the pseudocode
into working Rust.

Pseudocode:
{pseudocode}

Original task (context only):
{prompt}

Output ONE fenced rust code block and nothing else — a complete lib.rs
including `#[cfg(test)] mod tests` with the tests as #[test] fns:
```rust
// src/lib.rs
```"""

DIRECT_PY = """Implement the following task in Python.

Task:
{prompt}

Output TWO fenced code blocks and nothing else:
```python
# solution.py — complete, runnable module
```
```python
# test_solution.py — pytest tests importing the solution module
```"""

DIRECT_RS = """Implement the following task in Rust.

Task:
{prompt}

Output ONE fenced rust code block and nothing else — a complete lib.rs
including `#[cfg(test)] mod tests` with the tests as #[test] fns:
```rust
// src/lib.rs
```"""

FIX_RS = """Your previous Rust implementation failed verification. Here is the
compiler/test output:

{error}

Previous implementation:
```rust
{code}
```

Original task:
{prompt}

Output ONE corrected fenced rust code block and nothing else — the
COMPLETE lib.rs again (not a diff), including `#[cfg(test)] mod tests`:
```rust
// src/lib.rs
```"""

FIX_PY = """Your previous Python implementation failed verification. Here is the
pytest output:

{error}

Previous implementation:
```python
{code}
```

```python
{test_code}
```

Original task:
{prompt}

Output TWO corrected fenced code blocks and nothing else — the COMPLETE
solution.py then the COMPLETE test_solution.py:
```python
# solution.py
```
```python
# test_solution.py
```"""

RUST_CARGO_TOML = """[package]
name = "eval"
version = "0.0.0"
edition = "2021"

[dependencies]
serde = { version = "1", features = ["derive"] }
serde_yaml = "0.9"
serde_json = "1"
regex = "1"
chrono = "0.4"
"""


def litellm_key() -> str:
    """Fleet convention (opencode_profiles.litellm_key): env first, then
    secrets files — BENCH/CHABA preferred, ADA last (SEC-0081)."""
    for var in ("LITELLM_KEY", "LITELLM_KEY_BENCH", "LITELLM_KEY_CHABA",
                "LITELLM_KEY_ADA"):
        if os.environ.get(var):
            return os.environ[var]
    for name, vars_ in (
            ("litellm-keys.env", ("LITELLM_KEY_BENCH", "LITELLM_KEY_CHABA",
                                  "LITELLM_KEY", "LITELLM_KEY_ADA")),
            ("litellm-chaba.env", ("LITELLM_KEY",))):
        f = os.path.join(os.path.expanduser("~"), ".config", "secrets", name)
        if os.path.isfile(f):
            for line in open(f):
                for var in vars_:
                    if line.startswith(var + "="):
                        return line.split("=", 1)[1].strip().strip('"').strip("'")
    return ""


def litellm_generate(base: str, model: str, prompt: str,
                     max_tokens: int = 2048, timeout: int = 600,
                     reasoning_effort: str | None = None) -> tuple[str, dict]:
    key = litellm_key()
    if not key:
        raise RuntimeError("no litellm key (env LITELLM_KEY* or "
                           "~/.config/secrets/litellm-*.env)")
    payload = {
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "max_tokens": max_tokens,
        "temperature": 0.2,
        "stream": False,
    }
    if reasoning_effort:
        # reasoning models (e.g. or-free-nemotron-35) spend the whole
        # max_tokens budget thinking and return content=null otherwise
        payload["reasoning"] = {"effort": reasoning_effort}
    body = json.dumps(payload).encode()
    req = urllib.request.Request(
        base.rstrip("/") + "/v1/chat/completions", data=body,
        headers={"Authorization": f"Bearer {key}",
                 "Content-Type": "application/json"},
    )
    last = None
    for attempt in range(4):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                d = json.load(r)
                msg = d["choices"][0]["message"]
                content = msg.get("content")
                if content is None:
                    raise RuntimeError(
                        "empty content (reasoning model? try "
                        "--reasoning-effort low)")
                return content, d.get("usage") or {}
        except urllib.error.HTTPError as e:
            last = e
            if e.code not in (429, 500, 502, 503, 504):
                raise
            wait = 20 * (attempt + 1)
            print(f"[litellm] {e.code} busy — retry in {wait}s",
                  file=sys.stderr)
            time.sleep(wait)
        except (TimeoutError, urllib.error.URLError,
                ConnectionResetError) as e:
            last = e
            wait = 20 * (attempt + 1)
            print(f"[litellm] {type(e).__name__} — retry in {wait}s",
                  file=sys.stderr)
            time.sleep(wait)
    raise last


def openai_generate(base: str, model: str, prompt: str,
                    max_tokens: int = 2048,
                    timeout: int = 600) -> tuple[str, dict]:
    """OpenAI-compatible /v1/chat/completions, no auth — for tailnet-local
    servers like mn01 bitnet-server (llama-server fork). Same retry policy
    as litellm_generate minus the bearer key."""
    payload = {
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "max_tokens": max_tokens,
        "temperature": 0.2,
        "stream": False,
    }
    body = json.dumps(payload).encode()
    req = urllib.request.Request(
        base.rstrip("/") + "/v1/chat/completions", data=body,
        headers={"Content-Type": "application/json"},
    )
    last = None
    for attempt in range(4):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                d = json.load(r)
                content = d["choices"][0]["message"].get("content")
                if content is None:
                    raise RuntimeError("empty content")
                return content, d.get("usage") or {}
        except urllib.error.HTTPError as e:
            last = e
            if e.code not in (429, 500, 502, 503, 504):
                raise
            wait = 20 * (attempt + 1)
            print(f"[openai] {e.code} busy — retry in {wait}s",
                  file=sys.stderr)
            time.sleep(wait)
        except (TimeoutError, urllib.error.URLError,
                ConnectionResetError) as e:
            last = e
            wait = 20 * (attempt + 1)
            print(f"[openai] {type(e).__name__} — retry in {wait}s",
                  file=sys.stderr)
            time.sleep(wait)
    raise last


def ollama_generate(base: str, model: str, prompt: str,
                    num_predict: int = 2048, timeout: int = 600) -> tuple[str, dict]:
    body = json.dumps(
        {
            "model": model,
            "prompt": prompt,
            "stream": False,
            "think": False,
            "keep_alive": "30m",
            "options": {"temperature": 0.2, "num_predict": num_predict},
        }
    ).encode()
    req = urllib.request.Request(
        base.rstrip("/") + "/api/generate", data=body,
        headers={"Content-Type": "application/json"},
    )
    # ollama queues are shared with production lanes — 503 "server busy"
    # and cold-load stalls are transient; retry with backoff
    last = None
    for attempt in range(4):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                d = json.load(r)
                usage = {
                    "prompt_tokens": d.get("prompt_eval_count"),
                    "completion_tokens": d.get("eval_count"),
                    "total_tokens": (d.get("prompt_eval_count") or 0)
                                     + (d.get("eval_count") or 0) or None,
                }
                return d["response"], usage
        except urllib.error.HTTPError as e:
            last = e
            if e.code not in (429, 500, 502, 503, 504):
                raise
            wait = 20 * (attempt + 1)
            print(f"[ollama] {e.code} busy — retry in {wait}s",
                  file=sys.stderr)
            time.sleep(wait)
        except (TimeoutError, urllib.error.URLError) as e:
            last = e
            wait = 20 * (attempt + 1)
            print(f"[ollama] {type(e).__name__} — retry in {wait}s",
                  file=sys.stderr)
            time.sleep(wait)
    raise last


def extract_json(text: str) -> dict | None:
    text = text.strip()
    text = re.sub(r"^```(?:json)?|```$", "", text, flags=re.M).strip()
    try:
        return json.loads(text)
    except Exception:
        pass
    m = re.search(r"\{.*\}", text, flags=re.S)
    if m:
        try:
            return json.loads(m.group(0))
        except Exception:
            return None
    return None


def code_blocks(text: str, lang: str) -> list[str]:
    return re.findall(rf"```{lang}\s*\n(.*?)```", text, flags=re.S)


def verify_python(workdir: str, blocks: list[str]) -> dict:
    if len(blocks) < 2:
        return {"check": "parse_fail", "detail": f"expected 2 blocks, got {len(blocks)}"}
    sol, test = blocks[0], blocks[1]
    open(os.path.join(workdir, "solution.py"), "w").write(sol)
    open(os.path.join(workdir, "test_solution.py"), "w").write(test)
    try:
        p = subprocess.run(
            [sys.executable, "-m", "pytest", "-x", "-q", "--tb=short", "test_solution.py"],
            cwd=workdir, capture_output=True, text=True, timeout=120,
        )
    except subprocess.TimeoutExpired:
        return {"check": "pytest", "ok": False,
                "detail": "pytest timeout 120s (likely infinite loop in generated tests)"}
    tail = (p.stdout + p.stderr).strip().splitlines()
    return {
        "check": "pytest",
        "ok": p.returncode == 0,
        "detail": "\n".join(tail[-15:])[:2000],
    }


# ---------- rust verification (local cargo or remote host) ---------------

_rust_stage: dict = {}  # run-scoped staging state


def _rsync(host: str, *args: str) -> None:
    r = subprocess.run(["rsync", "-az", *args],
                       capture_output=True, text=True, timeout=120)
    if r.returncode != 0:
        raise RuntimeError(f"rsync to {host} failed: {r.stderr[-300:]}")


def _ssh(host: str, cmd: str, timeout: int = 600) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", host, cmd],
        capture_output=True, text=True, timeout=timeout)


def _rust_remote_setup(host: str, rdir: str, target: str) -> None:
    """One-time per run: ensure remote crate dir + Cargo.toml + src/."""
    if _rust_stage.get("remote_ready") == (host, rdir):
        return
    stage = os.path.join(SCRATCH, "rust-stage")
    os.makedirs(os.path.join(stage, "src"), exist_ok=True)
    toml_path = os.path.join(stage, "Cargo.toml")
    if not os.path.exists(toml_path) or \
            open(toml_path).read() != RUST_CARGO_TOML:
        open(toml_path, "w").write(RUST_CARGO_TOML)
    r = _ssh(host, f"mkdir -p {rdir}/src {target}")
    if r.returncode != 0:
        raise RuntimeError(f"remote mkdir on {host} failed: {r.stderr[-300:]}")
    _rsync(host, toml_path, f"{host}:{rdir}/Cargo.toml")
    _rust_stage["remote_ready"] = (host, rdir)


def verify_rust(workdir: str, blocks: list[str],
                remote: tuple[str, str, str] | None = None) -> dict:
    """remote = (ssh_host, remote_crate_dir, remote_target_dir)."""
    if not blocks:
        return {"check": "parse_fail", "detail": "no rust block"}
    code = blocks[0]

    if remote is None:
        crate = os.path.join(workdir, "crate")
        os.makedirs(os.path.join(crate, "src"), exist_ok=True)
        open(os.path.join(crate, "Cargo.toml"), "w").write(RUST_CARGO_TOML)
        open(os.path.join(crate, "src/lib.rs"), "w").write(code)
        env = dict(os.environ)
        env.setdefault("CARGO_TARGET_DIR",
                       os.path.join(SCRATCH, "rust-target"))
        try:
            p = subprocess.run(
                ["cargo", "test", "--lib", "--quiet"], cwd=crate,
                capture_output=True, text=True, timeout=600, env=env)
        except subprocess.TimeoutExpired:
            return {"check": "cargo", "ok": False,
                    "detail": "cargo test timeout 600s"}
        out = p.stdout + p.stderr
        rc = p.returncode
    else:
        host, rdir, target = remote
        stage = os.path.join(SCRATCH, "rust-stage")
        os.makedirs(os.path.join(stage, "src"), exist_ok=True)
        _rust_remote_setup(host, rdir, target)
        lib_path = os.path.join(stage, "src/lib.rs")
        open(lib_path, "w").write(code)
        _rsync(host, lib_path, f"{host}:{rdir}/src/lib.rs")
        cargo = "$HOME/.cargo/bin/cargo"
        try:
            p = _ssh(
                host,
                f"cd {rdir} && CARGO_TARGET_DIR={target} "
                f"{cargo} test --lib --quiet 2>&1",
                timeout=600)
        except subprocess.TimeoutExpired:
            return {"check": "cargo", "ok": False,
                    "detail": "remote cargo test timeout 600s"}
        out = p.stdout + (p.stderr or "")
        rc = p.returncode if p.returncode is not None else 1

    # ssh banner / motd noise from remote hosts — strip before classify
    lines_all = [l for l in out.strip().splitlines()
                 if "Authorized access" not in l
                 and "monitored and reported" not in l]
    out = "\n".join(lines_all)
    tail = lines_all
    ok = rc == 0
    compile_err = re.search(r"error(\[|:)", out) is not None
    test_fail = "FAILED" in out or "failures:" in out
    if ok:
        check = "cargo_test"
    elif compile_err:
        check = "cargo_check_fail"
    elif test_fail:
        check = "cargo_test_fail"
    else:
        check = "cargo_error"
    return {"check": check, "ok": ok, "detail": "\n".join(tail[-25:])[:3000],
            "raw_tail": "\n".join(tail[-60:])[:6000]}


def iter_corpus(corpus_dir: str):
    """Accept a corpus dir (pairs-*.jsonl / subset-*.jsonl) or a single
    .jsonl file (e.g. the coding subset, rust-tasks)."""
    if os.path.isfile(corpus_dir):
        with open(corpus_dir) as fh:
            for line in fh:
                yield json.loads(line)
        return
    for fn in sorted(os.listdir(corpus_dir)):
        if fn.endswith(".jsonl"):
            with open(os.path.join(corpus_dir, fn)) as fh:
                for line in fh:
                    yield json.loads(line)


def usage_add(row: dict, usage: dict, prefix: str) -> None:
    if not usage:
        return
    for k in ("prompt_tokens", "completion_tokens", "total_tokens"):
        v = usage.get(k)
        if isinstance(v, (int, float)):
            row[prefix + k] = row.get(prefix + k, 0) + int(v)


def run_arm_record(rec: dict, arm: str, args, gen_s1, gen_s2,
                   verifier, remote, rep: int = 0) -> dict:
    """One (record, arm, rep) evaluation with compile-fix loop."""
    prompt = (rec.get("prompt") or "").strip()
    tk = rec["task_key"]
    hint = rec.get("lang_hint")
    lang = args.lang
    ctx = prompt[:PROMPT_CAP]
    if rec.get("target_file"):
        ctx += (f"\n\nTarget file to implement: "
                f"{rec['target_file']}")

    row = {
        "task_key": tk, "tier": rec.get("tier"),
        "card_id": rec.get("card_id"),
        "target_file": rec.get("target_file"),
        "lang": lang, "arm": arm, "rep": rep,
        "stage1_model": args.stage1_model if arm != "direct" else None,
        "stage2_model": args.stage2_model,
        "stage2_backend": args.stage2_backend,
        "stage1_backend": args.backend,
    }
    t0 = time.time()

    # ---------- stage 1 ----------
    pseudo, tests_txt = "", "(none)"
    if arm != "direct":
        tmpl = STAGE1_TEMPLATE if arm == "pct" else STAGE1_PC_TEMPLATE
        try:
            s1, u1 = gen_s1(tmpl.format(prompt=ctx), args.stage1_tokens)
            usage_add(row, u1, "s1_")
            row["stage1_latency_s"] = round(time.time() - t0, 1)
            p1 = extract_json(s1)
            row["stage1_parse_ok"] = p1 is not None
            if p1:
                pc = p1.get("pseudocode", "")
                if isinstance(pc, list):
                    pc = "\n".join(str(x) for x in pc)
                pseudo = str(pc)[:4000]
                row["pseudocode"] = pseudo
                tests = p1.get("tests") or []
                row["n_tests"] = len(tests)
                tests_txt = "\n".join(f"- {t}" for t in tests) or "(none)"
        except Exception as e:  # noqa: BLE001
            row["stage1_error"] = f"{type(e).__name__}: {e}"[:300]
            row["stage1_parse_ok"] = False
            row["total_latency_s"] = round(time.time() - t0, 1)
            return row
        if arm == "pc":
            # pseudocode-only arm still emits tests slot as empty
            tests_txt = "(none)"

    # ---------- stage 2 (+ fix loop) ----------
    is_rs = lang == "rust"
    if arm == "direct":
        tpl = DIRECT_RS if is_rs else DIRECT_PY
    elif arm == "pc":
        tpl = STAGE2_RS_PC if is_rs else STAGE2_PY_PC
    else:
        tpl = STAGE2_RS if is_rs else STAGE2_PY

    def build_prompt(pseudo_=pseudo, tests_=tests_txt):
        if arm == "direct":
            return tpl.format(prompt=ctx)
        if arm == "pc":
            return tpl.format(pseudocode=pseudo_, prompt=ctx)
        return tpl.format(pseudocode=pseudo_, tests=tests_, prompt=ctx)

    prompt_s2 = build_prompt()
    code_so_far, test_so_far = "", ""
    s2_raw = ""
    verify = {"check": "skipped", "ok": False, "detail": ""}
    first_pass = None
    fix_iters = 0
    s2_calls = 0
    s2_lat = 0.0

    for it in range(args.fix_iters + 1):
        ts = time.time()
        try:
            s2, u2 = gen_s2(prompt_s2, args.stage2_tokens)
            s2_calls += 1
        except Exception as e:  # noqa: BLE001
            row["stage2_error"] = f"{type(e).__name__}: {e}"[:300]
            break
        s2_lat += time.time() - ts
        usage_add(row, u2, "s2_")
        if args.store_raw:
            s2_raw = s2  # keep last attempt — that's the verified code
        blocks = code_blocks(s2, "python" if not is_rs else "rust")
        if not blocks:
            verify = {"check": "parse_fail", "ok": False,
                      "detail": s2[-500:]}
            row["stage2_parse_ok"] = False
            if it == 0:
                first_pass = False
            # feed the parse failure back once as a fix iteration
            if it < args.fix_iters:
                fix_iters = it + 1
                prompt_s2 = (FIX_RS if is_rs else FIX_PY).format(
                    error="no fenced code block emitted",
                    code="(empty)", test_code="(empty)", prompt=ctx)
                continue
            break
        row["stage2_parse_ok"] = True
        if is_rs:
            code_so_far = blocks[0]
            wd = tempfile.mkdtemp(prefix="ne-", dir=SCRATCH)
            verify = verifier(wd, blocks, remote)
        else:
            wd = tempfile.mkdtemp(prefix="ne-", dir=SCRATCH)
            verify = verifier(wd, blocks)
        if it == 0:
            first_pass = bool(verify.get("ok"))
        if verify.get("ok"):
            break
        # schedule a fix iteration
        if it < args.fix_iters:
            fix_iters = it + 1
            err = (verify.get("raw_tail") or verify.get("detail") or "")[-3000:]
            if is_rs:
                prompt_s2 = FIX_RS.format(
                    error=err, code=code_so_far[:8000], prompt=ctx)
            else:
                prompt_s2 = FIX_PY.format(
                    error=err, code=blocks[0][:6000],
                    test_code=blocks[1][:4000] if len(blocks) > 1 else "",
                    prompt=ctx)
        else:
            break

    row["stage2_latency_s"] = round(s2_lat, 1)
    row["stage2_calls"] = s2_calls
    row["fix_iters"] = fix_iters
    row["first_pass_ok"] = first_pass
    row["final_ok"] = bool(verify.get("ok"))
    row["verify"] = {k: v for k, v in verify.items() if k != "raw_tail"}
    if verify.get("raw_tail") and not verify.get("ok"):
        row["verify"]["detail"] = (verify.get("detail") or "")
    if args.store_raw and s2_raw:
        row["stage2_raw"] = s2_raw[:60000]
    row["total_latency_s"] = round(time.time() - t0, 1)
    # roll s2 tokens into totals too (s2_ prefix kept separate already)
    tin = row.get("s1_prompt_tokens", 0) + row.get("s2_prompt_tokens", 0)
    tout = row.get("s1_completion_tokens", 0) + row.get("s2_completion_tokens", 0)
    if tin or tout:
        row["tokens_in"] = tin
        row["tokens_out"] = tout
    return row


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--corpus", default=DEFAULT_CORPUS)
    ap.add_argument("--limit", type=int, default=5,
                    help="records PER ARM")
    ap.add_argument("--offset", type=int, default=0)
    ap.add_argument("--lang", choices=["python", "rust"], default="python")
    ap.add_argument("--arms", default="direct,pct",
                    help="comma list of direct|pc|pct")
    ap.add_argument("--stage1-model", default="qwen3:0.6b")
    ap.add_argument("--stage2-model", default="qwen3:14b")
    ap.add_argument("--stage1-backend",
                    choices=["ollama", "litellm", "openai"],
                    default=None, help="default: same as --backend")
    ap.add_argument("--stage2-backend",
                    choices=["ollama", "litellm", "openai"],
                    default=None, help="default: same as --backend")
    ap.add_argument("--ollama", default="http://tony-omen:11434")
    ap.add_argument("--backend", choices=["ollama", "litellm", "openai"],
                    default="ollama")
    ap.add_argument("--litellm",
                    default=os.environ.get(
                        "NESTCODE_LITELLM", "http://100.102.134.91:4000"),
                    help="LiteLLM proxy base URL (backend=litellm)")
    ap.add_argument("--openai",
                    default=os.environ.get(
                        "NESTCODE_OPENAI", "http://100.106.196.22:11680"),
                    help="OpenAI-compatible base URL, no auth "
                         "(backend=openai — e.g. mn01 bitnet-server)")
    ap.add_argument("--reasoning-effort", default=None,
                    choices=["low", "medium", "high"],
                    help="litellm backend: cap reasoning-model thinking "
                         "(else they may return content=null)")
    ap.add_argument("--allow-weak-host", action="store_true",
                    help="override the weak-host model-size gate")
    ap.add_argument("--stage1-tokens", type=int, default=1024)
    ap.add_argument("--stage2-tokens", type=int, default=3072,
                    help="raise for reasoning models — thinking tokens "
                         "count against this budget")
    ap.add_argument("--fix-iters", type=int, default=3,
                    help="compile-fix iterations after first failure "
                         "(0 = single-shot, legacy behavior)")
    ap.add_argument("--reps", type=int, default=1,
                    help="repeat each (record, arm) N times — rows carry "
                         "a 'rep' index; dedup key includes it")
    ap.add_argument("--store-raw", action="store_true",
                    help="store raw stage-2 model output in results rows "
                         "(needed by score_diff.py for reference_diff "
                         "scoring; ~10-50KB/record)")
    ap.add_argument("--max-files", type=int, default=15,
                    help="skip records touching more files (spec too broad)")
    ap.add_argument("--rust-host", default=None,
                    help="ssh host with cargo for rust verify "
                         "(e.g. tony-dell); unset = local cargo")
    ap.add_argument("--rust-dir", default="~/nestcode-eval/crate",
                    help="remote crate dir on --rust-host")
    ap.add_argument("--rust-target", default="~/nestcode-eval/target",
                    help="remote CARGO_TARGET_DIR on --rust-host")
    ap.add_argument("--out", default=None)
    args = ap.parse_args()

    args.stage1_backend = args.stage1_backend or args.backend
    args.stage2_backend = args.stage2_backend or args.backend

    # Host-suitability gate (SYS-3598): idc03's ollama is declared
    # embed-fallback-only in SSOT — a 4-core VPS. Pointing >=4B models at
    # it produces ~10min/request timeouts, and ollama keeps generating
    # server-side after client disconnect, so every timed-out call leaves
    # a zombie runner burning CPU for tens of minutes.
    for be, mdl, nm in ((args.backend, args.stage1_model, "stage1"),
                        (args.stage2_backend, args.stage2_model, "stage2")):
        weak = (be == "ollama"
                and any(h in args.ollama for h in ("idc03", "100.102.134.91")))
        if weak and not args.allow_weak_host:
            def _params_b(model: str) -> float:
                m = re.search(r"(\d+(?:\.\d+)?)\s*b\b", model, re.I)
                return float(m.group(1)) if m else 0.0
            big = _params_b(mdl)
            if big >= 4.0:
                ap.error(
                    f"{args.ollama} is a weak generative host "
                    f"(embed-fallback only per SSOT); {nm} model {mdl} "
                    f"is {big}B-class and will time out while leaving "
                    f"zombie generations. Use a GPU/large-RAM host or "
                    f"pass --allow-weak-host to override.")

    arms = [a.strip() for a in args.arms.split(",") if a.strip()]
    for a in arms:
        if a not in ("direct", "pc", "pct"):
            ap.error(f"unknown arm {a!r} — direct|pc|pct")

    stamp = time.strftime("%Y%m%d-%H%M%S")
    out_path = args.out or os.path.join(
        REPO, "evals/nestcode", f"results-{args.lang}-{stamp}.jsonl")
    os.makedirs(SCRATCH, exist_ok=True)

    def make_gen(backend: str):
        if backend == "litellm":
            endpoint = args.litellm
            def gen(model, prompt, num_predict):
                return litellm_generate(
                    endpoint, model, prompt, max_tokens=num_predict,
                    reasoning_effort=args.reasoning_effort)
            warm = lambda model: gen(model, "ok", 64)  # noqa: E731
        elif backend == "openai":
            endpoint = args.openai
            def gen(model, prompt, num_predict):
                return openai_generate(
                    endpoint, model, prompt, max_tokens=num_predict)
            warm = lambda model: gen(model, "ok", 64)  # noqa: E731
        else:
            def gen(model, prompt, num_predict):
                return ollama_generate(
                    args.ollama, model, prompt, num_predict=num_predict)
            warm = lambda model: ollama_generate(
                args.ollama, model, "ok", num_predict=4, timeout=900)  # noqa: E731
        return gen, warm

    gen_s1_all, warm_s1 = make_gen(args.stage1_backend)
    gen_s2_all, warm_s2 = make_gen(args.stage2_backend)
    # per-call wrappers bind the model at call time via args
    def gen_s1(prompt, num_predict):
        return gen_s1_all(args.stage1_model, prompt, num_predict)

    def gen_s2(prompt, num_predict):
        return gen_s2_all(args.stage2_model, prompt, num_predict)

    models = set()
    if "direct" not in arms:
        models.add((args.stage1_backend, args.stage1_model))
    models.add((args.stage2_backend, args.stage2_model))
    warm_map = {(args.stage1_backend, args.stage1_model): warm_s1,
                (args.stage2_backend, args.stage2_model): warm_s2}
    for be, m in models:
        try:
            warm_map[(be, m)](m)
        except Exception as e:  # noqa: BLE001
            print(f"[warmup] {be}/{m}: {e}", file=sys.stderr)

    remote = None
    if args.lang == "rust" and args.rust_host:
        remote = (args.rust_host,
                  os.path.expanduser(args.rust_dir),
                  os.path.expanduser(args.rust_target))
        try:
            _rust_remote_setup(args.rust_host, remote[1], remote[2])
        except Exception as e:  # noqa: BLE001
            print(f"[rust-remote] setup failed: {e} — falling back to "
                  f"local cargo", file=sys.stderr)
            remote = None

    verifier = verify_rust if args.lang == "rust" else verify_python

    # select records once (shared across arms)
    selected = []
    seen = 0
    for rec in iter_corpus(args.corpus):
        if seen < args.offset:
            seen += 1
            continue
        seen += 1
        prompt = (rec.get("prompt") or "").strip()
        if not prompt or len(prompt) < 80:
            continue
        if rec.get("n_files", 0) > args.max_files:
            continue
        hint = rec.get("lang_hint")
        if hint == "python" and args.lang != "python":
            continue
        if hint == "rust" and args.lang != "rust":
            continue
        if hint in ("other", ".sh"):
            continue  # no verifier for shell/other yet
        if args.lang == "rust" and not hint and not any(
                f.endswith(".rs") for f in rec.get("files", [])):
            continue
        selected.append(rec)
    selected = selected[: args.limit]

    existing = set()
    if os.path.exists(out_path):
        with open(out_path) as fh:
            for l in fh:
                try:
                    r = json.loads(l)
                    existing.add((r.get("task_key"), r.get("arm"),
                                  r.get("stage1_model"),
                                  r.get("stage2_model"),
                                  r.get("rep", 0)))
                except Exception:
                    pass

    with open(out_path, "a") as out:
        for arm in arms:
            done = 0
            total = len(selected) * args.reps
            for rec in selected:
                for rep in range(args.reps):
                    # mirror row["stage1_model"]: None on the direct arm
                    # (else dedup never matches resumed direct rows)
                    s1_key = args.stage1_model if arm != "direct" else None
                    key = (rec["task_key"], arm, s1_key,
                           args.stage2_model, rep)
                    if key in existing:
                        continue
                    row = run_arm_record(rec, arm, args, gen_s1, gen_s2,
                                         verifier, remote, rep=rep)
                    out.write(json.dumps(row, ensure_ascii=False) + "\n")
                    out.flush()
                    done += 1
                    print(f"[{arm} rep{rep} {done}/{total}] "
                          f"{rec['task_key']}: "
                          f"s1={row.get('stage1_parse_ok')} "
                          f"s2={row.get('stage2_parse_ok')} "
                          f"first={row.get('first_pass_ok')} "
                          f"final={row.get('final_ok')} "
                          f"fix={row.get('fix_iters')} "
                          f"check={row.get('verify', {}).get('check')} "
                          f"({row.get('total_latency_s')}s)", flush=True)
    print(f"[+] results -> {out_path}", file=sys.stderr)


if __name__ == "__main__":
    main()
