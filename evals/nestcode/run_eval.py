#!/usr/bin/env python3
"""NestCode two-stage eval harness (OPS-3566, feeds OPS-3522).

Per corpus record (evals/nestcode/corpus/pairs-*.jsonl):
  stage-1: prompt/spec -> JSON {pseudocode, tests[]}   (small model)
  stage-2: pseudocode+tests+lang -> implementation code (larger model)
  verify:  write scratch project, run real checks (pytest / cargo test)

Results append to a JSONL results file — one row per record per run.

Usage:
  python3 run_eval.py --limit 5 \
      --stage1-model qwen3:0.6b --stage2-model qwen3:14b --lang python
  python3 run_eval.py --backend litellm --limit 5 \
      --stage1-model gemini-3.5-flash-lite-free \
      --stage2-model or-free-nemotron-35 --lang python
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
                     reasoning_effort: str | None = None) -> str:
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
                msg = json.load(r)["choices"][0]["message"]
                content = msg.get("content")
                if content is None:
                    raise RuntimeError(
                        "empty content (reasoning model? try "
                        "--reasoning-effort low)")
                return content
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


def ollama_generate(base: str, model: str, prompt: str,
                    num_predict: int = 2048, timeout: int = 600) -> str:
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
                return json.load(r)["response"]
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
    p = subprocess.run(
        [sys.executable, "-m", "pytest", "-x", "-q", "--tb=short", "test_solution.py"],
        cwd=workdir, capture_output=True, text=True, timeout=120,
    )
    tail = (p.stdout + p.stderr).strip().splitlines()
    return {
        "check": "pytest",
        "ok": p.returncode == 0,
        "detail": "\n".join(tail[-15:])[:2000],
    }


def verify_rust(workdir: str, blocks: list[str]) -> dict:
    if not blocks:
        return {"check": "parse_fail", "detail": "no rust block"}
    crate = os.path.join(workdir, "crate")
    os.makedirs(os.path.join(crate, "src"), exist_ok=True)
    open(os.path.join(crate, "Cargo.toml"), "w").write(
        '[package]\nname = "eval"\nversion = "0.0.0"\nedition = "2021"\n'
    )
    open(os.path.join(crate, "src/lib.rs"), "w").write(blocks[0])
    p = subprocess.run(
        ["cargo", "test", "--lib", "--quiet"], cwd=crate,
        capture_output=True, text=True, timeout=300,
    )
    tail = (p.stdout + p.stderr).strip().splitlines()
    ok = p.returncode == 0
    check = "cargo_test" if ok or "test result" in "\n".join(tail) else "cargo_check_fail"
    if not ok and "error" not in "\n".join(tail).lower():
        check = "cargo_test_fail"
    return {"check": check, "ok": ok, "detail": "\n".join(tail[-15:])[:2000]}


def iter_corpus(corpus_dir: str):
    """Accept a corpus dir (pairs-*.jsonl / subset-*.jsonl) or a single
    .jsonl file (e.g. the coding subset)."""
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


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--corpus", default=DEFAULT_CORPUS)
    ap.add_argument("--limit", type=int, default=5)
    ap.add_argument("--offset", type=int, default=0)
    ap.add_argument("--lang", choices=["python", "rust"], default="python")
    ap.add_argument("--stage1-model", default="qwen3:0.6b")
    ap.add_argument("--stage2-model", default="qwen3:14b")
    ap.add_argument("--ollama", default="http://tony-omen:11434")
    ap.add_argument("--backend", choices=["ollama", "litellm"],
                    default="ollama")
    ap.add_argument("--litellm",
                    default=os.environ.get(
                        "NESTCODE_LITELLM", "http://100.102.134.91:4000"),
                    help="LiteLLM proxy base URL (backend=litellm)")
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
    ap.add_argument("--max-files", type=int, default=15,
                    help="skip records touching more files (spec too broad)")
    ap.add_argument("--out", default=None)
    args = ap.parse_args()

    # Host-suitability gate (SYS-3598): idc03's ollama is declared
    # embed-fallback-only in SSOT — a 4-core VPS. Pointing >=4B models at
    # it produces ~10min/request timeouts, and ollama keeps generating
    # server-side after client disconnect, so every timed-out call leaves
    # a zombie runner burning CPU for tens of minutes.
    weak = (args.backend == "ollama"
            and any(h in args.ollama for h in ("idc03", "100.102.134.91")))
    if weak and not args.allow_weak_host:
        def _params_b(model: str) -> float:
            m = re.search(r"(\d+(?:\.\d+)?)\s*b\b", model, re.I)
            return float(m.group(1)) if m else 0.0
        big = max(_params_b(args.stage1_model), _params_b(args.stage2_model))
        if big >= 4.0:
            ap.error(
                f"{args.ollama} is a weak generative host (embed-fallback "
                f"only per SSOT); {args.stage1_model}/{args.stage2_model} "
                f"is {big}B-class and will time out while leaving zombie "
                f"generations. Use a GPU/large-RAM host or pass "
                f"--allow-weak-host to override.")

    stamp = time.strftime("%Y%m%d-%H%M%S")
    out_path = args.out or os.path.join(
        REPO, "evals/nestcode", f"results-{args.lang}-{stamp}.jsonl")
    os.makedirs(SCRATCH, exist_ok=True)

    template = STAGE2_PY if args.lang == "python" else STAGE2_RS
    verifier = verify_python if args.lang == "python" else verify_rust
    if args.backend == "litellm":
        endpoint = args.litellm
        gen = lambda model, prompt, num_predict: litellm_generate(
            endpoint, model, prompt, max_tokens=num_predict,
            reasoning_effort=args.reasoning_effort)  # noqa: E731
        # reasoning models need headroom even for a warmup ping
        warm = lambda model: gen(model, "ok", 64)  # noqa: E731
    else:
        gen = lambda model, prompt, num_predict: ollama_generate(
            args.ollama, model, prompt, num_predict=num_predict)  # noqa: E731
        warm = lambda model: ollama_generate(
            args.ollama, model, "ok", num_predict=4, timeout=900)  # noqa: E731
    for m in (args.stage1_model, args.stage2_model):
        try:
            warm(m)
        except Exception as e:  # noqa: BLE001
            print(f"[warmup] {m}: {e}", file=sys.stderr)

    seen = done_keys = 0
    seen_keys = set()
    existing = set()
    if os.path.exists(out_path):
        with open(out_path) as fh:
            existing = {json.loads(l)["task_key"] for l in fh}

    with open(out_path, "a") as out:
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
            # subset records carry lang_hint/target_file — honor them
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
            tk = rec["task_key"]
            if tk in existing or tk in seen_keys:
                continue
            seen_keys.add(tk)
            if done_keys >= args.limit:
                break
            t0 = time.time()
            ctx = prompt[:PROMPT_CAP]
            if rec.get("target_file"):
                ctx += (f"\n\nTarget file to implement: "
                        f"{rec['target_file']}")
            row = {
                "task_key": tk, "card_id": rec.get("card_id"),
                "target_file": rec.get("target_file"),
                "lang": args.lang,
                "stage1_model": args.stage1_model,
                "stage2_model": args.stage2_model,
                "backend": args.backend,
            }
            try:
                s1 = gen(args.stage1_model,
                         STAGE1_TEMPLATE.format(prompt=ctx),
                         num_predict=args.stage1_tokens)
                row["stage1_latency_s"] = round(time.time() - t0, 1)
                p1 = extract_json(s1)
                row["stage1_parse_ok"] = p1 is not None
                if not p1:
                    row.update(stage2_parse_ok=False, verify={"check": "skipped"})
                else:
                    pc = p1.get("pseudocode", "")
                    if isinstance(pc, list):
                        pc = "\n".join(str(x) for x in pc)
                    row["pseudocode"] = str(pc)[:4000]
                    row["n_tests"] = len(p1.get("tests") or [])
                    s2 = gen(args.stage2_model,
                             template.format(
                            pseudocode=row["pseudocode"],
                            tests="\n".join(f"- {t}" for t in (p1.get("tests") or [])) or "(none)",
                            prompt=ctx),
                        num_predict=args.stage2_tokens)
                    blocks = code_blocks(s2, "python" if args.lang == "python" else "rust")
                    row["stage2_parse_ok"] = bool(blocks)
                    if blocks:
                        wd = tempfile.mkdtemp(prefix="ne-", dir=SCRATCH)
                        row["verify"] = verifier(wd, blocks)
                    else:
                        row["verify"] = {"check": "parse_fail", "detail": s2[-500:]}
            except Exception as e:  # noqa: BLE001 — record and continue
                row["error"] = f"{type(e).__name__}: {e}"[:300]
            row["total_latency_s"] = round(time.time() - t0, 1)
            out.write(json.dumps(row, ensure_ascii=False) + "\n")
            out.flush()
            done_keys += 1
            print(f"[{done_keys}/{args.limit}] {tk}: "
                  f"s1={row.get('stage1_parse_ok')} s2={row.get('stage2_parse_ok')} "
                  f"verify={row.get('verify', {}).get('check')} "
                  f"ok={row.get('verify', {}).get('ok')} "
                  f"({row['total_latency_s']}s)", flush=True)
    print(f"[+] results -> {out_path}", file=sys.stderr)


if __name__ == "__main__":
    main()
