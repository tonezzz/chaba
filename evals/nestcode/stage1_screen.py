#!/usr/bin/env python3
"""NestCode stage-1 format-adherence screen (card
nestcode-p0-followup-reps-ref-tests).

The P0 pilot showed stage-1 JSON reliability is the gate: llama3.2:3b
parsed ~8%, hermes3:8b 64%, gemini-flash-lite-free 100%. This script
measures stage1_parse_ok per (model, template) over the rust-tasks
corpus WITHOUT running stage-2 — the metric is format adherence only.

For each record x template (pc|pct) x model: one ollama /api/generate
call with run_eval's STAGE1_*_TEMPLATE, then extract_json. Rows are
appended to a results jsonl for summarize/audit.

Usage:
  python3 stage1_screen.py --ollama http://tony-omen.taila0626a.ts.net:11434 \
      --models hermes3:8b,qwen3:14b --templates pc,pct \
      --corpus rust-tasks.jsonl --out results-stage1-screen.jsonl
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from run_eval import (STAGE1_TEMPLATE, STAGE1_PC_TEMPLATE,  # noqa: E402
                      extract_json, litellm_generate, ollama_generate,
                      openai_generate, iter_corpus)

PROMPT_CAP = 6000


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--corpus", default="rust-tasks.jsonl")
    ap.add_argument("--ollama", default="http://tony-omen:11434")
    ap.add_argument("--backend", choices=["ollama", "litellm", "openai"],
                    default="ollama")
    ap.add_argument("--litellm",
                    default=os.environ.get(
                        "NESTCODE_LITELLM", "http://100.102.134.91:4000"))
    ap.add_argument("--openai",
                    default=os.environ.get(
                        "NESTCODE_OPENAI", "http://100.106.196.22:11680"),
                    help="OpenAI-compatible base URL, no auth "
                         "(backend=openai — e.g. mn01 bitnet-server)")
    ap.add_argument("--models", required=True,
                    help="comma list of ollama model names")
    ap.add_argument("--templates", default="pc,pct",
                    help="comma list of pc|pct stage-1 templates")
    ap.add_argument("--tokens", type=int, default=1024,
                    help="num_predict for stage-1 (parity with "
                         "run_eval --stage1-tokens)")
    ap.add_argument("--limit", type=int, default=0, help="0 = all")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    recs = []
    for rec in iter_corpus(args.corpus):
        prompt = (rec.get("prompt") or "").strip()
        if len(prompt) < 80:
            continue
        recs.append(rec)
        if args.limit and len(recs) >= args.limit:
            break

    if args.backend == "litellm":
        def gen(model, prompt, num_predict):
            return litellm_generate(
                args.litellm, model, prompt, max_tokens=num_predict,
                timeout=900)
        warm = lambda model: gen(model, "ok", 64)  # noqa: E731
    elif args.backend == "openai":
        def gen(model, prompt, num_predict):
            return openai_generate(
                args.openai, model, prompt, max_tokens=num_predict,
                timeout=900)
        warm = lambda model: gen(model, "ok", 64)  # noqa: E731
    else:
        def gen(model, prompt, num_predict):
            return ollama_generate(
                args.ollama, model, prompt, num_predict=num_predict,
                timeout=900)
        warm = lambda model: gen(model, "ok", 4)  # noqa: E731

    models = [m.strip() for m in args.models.split(",") if m.strip()]
    tmpls = {"pc": STAGE1_PC_TEMPLATE, "pct": STAGE1_TEMPLATE}
    temps = [t.strip() for t in args.templates.split(",") if t.strip()]
    for t in temps:
        if t not in tmpls:
            ap.error(f"unknown template {t!r} — pc|pct")

    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    existing = set()
    if os.path.exists(args.out):
        with open(args.out) as fh:
            for line in fh:
                try:
                    r = json.loads(line)
                    existing.add((r.get("task_key"), r.get("template"),
                                  r.get("model"), r.get("backend")))
                except json.JSONDecodeError:
                    pass

    with open(args.out, "a") as out:
        for model in models:
            # warm the model once (cold load on shared GPU lane)
            try:
                warm(model)
            except Exception as e:  # noqa: BLE001
                print(f"[warmup] {model}: {e}", file=sys.stderr)
            for tname in temps:
                tmpl = tmpls[tname]
                for i, rec in enumerate(recs):
                    key = (rec["task_key"], tname, model, args.backend)
                    if key in existing:
                        continue
                    ctx = rec["prompt"][:PROMPT_CAP]
                    if rec.get("target_file"):
                        ctx += (f"\n\nTarget file to implement: "
                                f"{rec['target_file']}")
                    row = {"task_key": rec["task_key"],
                           "tier": rec.get("tier"),
                           "template": tname, "model": model,
                           "backend": args.backend,
                           "endpoint": (args.litellm if args.backend
                                        == "litellm"
                                        else args.openai
                                        if args.backend == "openai"
                                        else args.ollama)}
                    t0 = time.time()
                    try:
                        text, usage = gen(model, tmpl.format(prompt=ctx),
                                          args.tokens)
                        p = extract_json(text)
                        row["stage1_parse_ok"] = p is not None
                        if p is not None:
                            row["has_pseudocode"] = bool(
                                str(p.get("pseudocode", "")).strip())
                            row["n_tests"] = len(p.get("tests") or [])
                        row["raw_head"] = text[:300]
                        for k in ("prompt_tokens", "completion_tokens",
                                  "total_tokens"):
                            v = usage.get(k)
                            if isinstance(v, (int, float)):
                                row[k] = int(v)
                    except Exception as e:  # noqa: BLE001
                        row["stage1_parse_ok"] = False
                        row["error"] = f"{type(e).__name__}: {e}"[:300]
                    row["latency_s"] = round(time.time() - t0, 1)
                    out.write(json.dumps(row, ensure_ascii=False) + "\n")
                    out.flush()
                    print(f"[{model} {tname} {i+1}/{len(recs)}] "
                          f"{rec['task_key']}: "
                          f"parse={row['stage1_parse_ok']} "
                          f"({row['latency_s']}s)", flush=True)
    print(f"[+] results -> {args.out}", file=sys.stderr)


if __name__ == "__main__":
    main()
