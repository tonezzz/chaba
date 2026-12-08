#!/usr/bin/env python3
"""spec-decode-bench.py — llama.cpp speculative-decoding bench harness.

Card: llm-speculative-decode-bench (BEN-2057). Reuses model-speed.py's
fixed 3-prompt SUITE and streamed-metric conventions so numbers compare
same-session against the ollama llama3.2:3b baseline.

Arms (selected with --arm):
  ollama   native /api/generate on ollama llama3.2:3b (GPU-resident
           baseline; precise eval_count/eval_duration)
  plain    llama-server OpenAI-compat /v1/chat/completions, target only
  spec     same endpoint, server started with --model-draft (acceptance
           stats taken from llama.cpp `timings.draft_n*` response fields
           when present, plus server-log parse upstream)
  spec2p   same endpoint, two concurrent gen500 calls (cheap contention
           probe — reports per-request and aggregate decode tok/s)
  quality  non-streamed greedy calls, keeps full text — run under both
           server modes and diff outputs (spec decode is lossless by
           construction; verify)

Runs the SUITE N times (--runs, default 2), warmup call first. Writes a
single JSON result blob to --out (append-mode accumulate per arm).

Designed to run on the GPU host (localhost endpoints); invoke via
`ssh tony-omen python3 ~/bench/spec-decode-20261208/spec-decode-bench.py ...`
"""
import argparse
import json
import threading
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

SUITE = [
    {"id": "short_qa", "max_tokens": 32,
     "prompt": "What is the capital of Thailand? Answer in one sentence."},
    {"id": "gen500", "max_tokens": 600,
     "prompt": "Write a detailed 500-word explanation of how a transformer "
               "neural network works."},
    {"id": "thai", "max_tokens": 200,
     "prompt": "อธิบายวิธีทำต้มยำกุ้งแบบสั้น ๆ"},
]


def _post_stream(url, payload, timeout):
    req = urllib.request.Request(
        url, data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        for raw in r:
            line = raw.decode("utf-8", "replace").strip()
            if not line or line == "data: [DONE]":
                continue
            if line.startswith("data:"):
                line = line[5:].strip()
            try:
                yield time.monotonic(), json.loads(line)
            except json.JSONDecodeError:
                continue


def ollama_generate(base_url, model, prompt, max_tokens, timeout):
    payload = {"model": model, "prompt": prompt, "stream": True,
               "options": {"num_predict": max_tokens, "temperature": 0}}
    t0 = time.monotonic()
    ttft = None
    last = None
    for ts, obj in _post_stream(base_url.rstrip("/") + "/api/generate",
                                payload, timeout):
        if ttft is None and obj.get("response"):
            ttft = ts - t0
        last = obj
        if obj.get("done"):
            break
    wall = time.monotonic() - t0
    last = last or {}
    eval_ns = last.get("eval_duration") or 0
    return {
        "ttft_ms": round((ttft or wall) * 1000),
        "wall_ms": round(wall * 1000),
        "completion_tokens": last.get("eval_count") or 0,
        "decode_toks": round((last.get("eval_count") or 0) / (eval_ns / 1e9), 2)
                     if eval_ns else None,
        "prefill_toks": round((last.get("prompt_eval_count") or 0) /
                            ((last.get("prompt_eval_duration") or 1) / 1e9), 2),
        "load_ms": round((last.get("load_duration") or 0) / 1e6),
        "text": last.get("response") or "",
    }


def openai_chat(base_url, model, prompt, max_tokens, timeout, stream=True):
    """OpenAI-compat chat; captures llama.cpp `timings` extension when the
    server emits it (incl. draft_n / draft_n_accepted for spec decode)."""
    payload = {
        "model": model, "temperature": 0, "seed": 42,
        "messages": [{"role": "user", "content": prompt}],
        "max_tokens": max_tokens, "stream": stream,
        "stream_options": {"include_usage": True}}
    url = base_url.rstrip("/") + "/v1/chat/completions"
    t0 = time.monotonic()
    if not stream:
        req = urllib.request.Request(
            url, data=json.dumps(payload).encode(),
            headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            obj = json.loads(r.read())
        wall = time.monotonic() - t0
        msg = ((obj.get("choices") or [{}])[0].get("message") or {})
        usage = obj.get("usage") or {}
        tim = obj.get("timings") or {}
        return {
            "ttft_ms": None, "wall_ms": round(wall * 1000),
            "completion_tokens": usage.get("completion_tokens"),
            "decode_toks": round(tim.get("predicted_per_second"), 2)
                           if tim.get("predicted_per_second") else
                           (round(usage.get("completion_tokens", 0) /
                                  (tim.get("predicted_ms", 1) / 1000), 2)
                            if tim.get("predicted_ms") else None),
            "timings": tim or None,
            "usage": usage or None,
            "text": msg.get("content") or "",
        }
    ttft = None
    chunks = 0
    usage = {}
    timings = None
    text_parts = []
    first_t = last_t = None
    for ts, obj in _post_stream(url, payload, timeout):
        delta = ((obj.get("choices") or [{}])[0].get("delta") or {})
        if delta.get("content"):
            chunks += 1
            last_t = ts
            text_parts.append(delta["content"])
            if ttft is None:
                ttft = ts - t0
                first_t = ts
        if obj.get("usage"):
            usage = obj["usage"]
        if obj.get("timings"):
            timings = obj["timings"]
    wall = time.monotonic() - t0
    comp = usage.get("completion_tokens") or chunks
    decode_s = (last_t - first_t) if (first_t and last_t and last_t > first_t) else None
    return {
        "ttft_ms": round((ttft or wall) * 1000),
        "wall_ms": round(wall * 1000),
        "completion_tokens": comp,
        "decode_toks": round(comp / decode_s, 2) if decode_s else
                      (round(timings["predicted_per_second"], 2)
                       if timings and timings.get("predicted_per_second") else None),
        "timings": timings,
        "token_source": "usage" if usage else "chunks",
        "text": "".join(text_parts),
    }


def _one(arm, base_url, model, p, timeout):
    if arm == "ollama":
        return ollama_generate(base_url, model, p["prompt"],
                               p["max_tokens"], timeout)
    stream = arm != "quality"
    return openai_chat(base_url, model, p["prompt"],
                       p["max_tokens"], timeout, stream=stream)


def _spec2p(base_url, model, timeout):
    p = next(s for s in SUITE if s["id"] == "gen500")
    out = [None, None]

    def worker(i):
        out[i] = openai_chat(base_url, model, p["prompt"],
                             p["max_tokens"], timeout)

    t0 = time.monotonic()
    ts = [threading.Thread(target=worker, args=(i,)) for i in (0, 1)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    wall = time.monotonic() - t0
    toks = sum((r or {}).get("completion_tokens") or 0 for r in out)
    return {"wall_ms": round(wall * 1000), "total_tokens": toks,
            "aggregate_toks": round(toks / wall, 2) if wall else None,
            "runs": out}


def _median(xs):
    xs = sorted(x for x in xs if x is not None)
    if not xs:
        return None
    m = len(xs) // 2
    return xs[m] if len(xs) % 2 else (xs[m - 1] + xs[m]) / 2


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--arm", required=True,
                    choices=["ollama", "plain", "spec", "spec2p", "quality"])
    ap.add_argument("--base-url", default="http://127.0.0.1:11434")
    ap.add_argument("--model", default="llama3.2:3b")
    ap.add_argument("--runs", type=int, default=2)
    ap.add_argument("--timeout", type=float, default=300)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    result = {"arm": args.arm, "base_url": args.base_url,
              "model": args.model, "runs": args.runs,
              "at": datetime.now(timezone.utc).isoformat()}

    if args.arm == "spec2p":
        result["spec2p"] = _spec2p(args.base_url, args.model, args.timeout)
    else:
        # warmup (also forces model load for ollama)
        try:
            _one(args.arm, args.base_url, args.model, SUITE[0], args.timeout)
        except Exception as e:
            result["warmup_error"] = repr(e)
        per_prompt = []
        for p in SUITE:
            runs = []
            for _ in range(args.runs):
                try:
                    runs.append(_one(args.arm, args.base_url, args.model,
                                     p, args.timeout))
                except Exception as e:
                    runs.append({"error": repr(e)})
            per_prompt.append({
                "id": p["id"], "max_tokens": p["max_tokens"],
                "runs": runs,
                "median_decode_toks": _median(
                    [r.get("decode_toks") for r in runs]),
                "median_ttft_ms": _median(
                    [r.get("ttft_ms") for r in runs]),
                "draft_n": [((r.get("timings") or {}).get("draft_n"))
                            for r in runs],
                "draft_n_accepted": [((r.get("timings") or {})
                                      .get("draft_n_accepted"))
                                     for r in runs],
            })
        result["per_prompt"] = per_prompt
        result["median_decode_toks"] = _median(
            [pp["median_decode_toks"] for pp in per_prompt])

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    blob = []
    if out.exists():
        try:
            blob = json.loads(out.read_text())
        except Exception:
            blob = []
    blob.append(result)
    out.write_text(json.dumps(blob, indent=2, ensure_ascii=False))
    print(json.dumps({k: result[k] for k in
                      ("arm", "median_decode_toks", "warmup_error")
                      if k in result}, ensure_ascii=False))


if __name__ == "__main__":
    main()
