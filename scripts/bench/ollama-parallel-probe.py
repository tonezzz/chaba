#!/usr/bin/env python3
"""ollama-parallel-probe.py — concurrency + embed probe for the Ollama fleet.

Card: ollama-fleet-tune-bench-ansible. Companion to model-speed.py (which
measures single-stream decode/TTFT); this probe measures how N concurrent
requests share the server — the OLLAMA_NUM_PARALLEL / MAX_LOADED_MODELS
surface the fleet tune converges through ansible/playbooks/ollama-tune.yml.

Generate mode (default): for each level in --parallel (default sweep
1,2,4), fire N concurrent POST /api/generate (stream:false,
num_predict=200, fixed prompt) --runs times. Per-request wall_ms,
server-side total/eval durations, derived decode tok/s and queue-wait;
aggregate throughput = sum(eval tokens)/max(batch wall). A single streamed
request per level measures first-byte (TTFT) latency. Verdict compares
aggregate tok/s across levels: ~Nx at N=2 => parallel slots engaged,
~1x => serialized behind one runner.

Embed mode (--embed): POST /api/embed with a fixed batch of inputs,
--runs times, reports median/mean wall ms and per-doc ms for the model
(typically bge-m3 / nomic-embed-text).

Transport: direct urllib for tailnet-reachable hosts; --ssh pipes each
request through `ssh <host> curl --data-binary @-` to a loopback URL
(tony-dell's ollama is 127.0.0.1-only). SSH handshake latency is included
in wall_ms — identical before/after, so deltas stay meaningful.

Stdlib only. JSON results land under reports/model-bench/ (repo-relative
by default; --out overrides).

Usage:
  ollama-parallel-probe.py --base-url http://100.123.163.11:11434 \
      --model llama3.2:3b --host-tag idc03
  ollama-parallel-probe.py --ssh tony-dell --model qwen2.5:7b-instruct \
      --host-tag tony-dell --parallel 1,2,4 --runs 2
  ollama-parallel-probe.py --base-url http://127.0.0.1:11434 --embed \
      --model bge-m3:latest --host-tag omen --runs 5
"""
import argparse
import json
import os
import re
import subprocess
import sys
import threading
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

def _repo_root():
    """Repo root for report output — no fixed-depth parents[N] index.

    Walks up from this file for checkout markers (.git is a file in
    linked worktrees; reports/ and docs/ssot cover .git-less copies),
    then falls back to the canonical <root>/scripts/bench layout, then
    cwd — a shallow copy gets a writable reports dir, not IndexError.
    """
    here = Path(__file__).resolve().parent
    for d in (here, *here.parents):
        if ((d / ".git").exists() or (d / "reports").is_dir()
                or (d / "docs" / "ssot").is_dir()):
            return d
    if here.name == "bench" and here.parent.name == "scripts":
        return here.parent.parent
    return Path.cwd()


REPO_REPORTS = _repo_root() / "reports" / "model-bench"

DEFAULT_PROMPT = (
    "Write a detailed explanation of how a transformer neural network "
    "works, covering attention, positional encoding, and training."
)
EMBED_INPUTS = [
    "The quick brown fox jumps over the lazy dog.",
    "Ollama is a local LLM runtime for running models on your own hardware.",
    " embeddings convert text into dense vectors for semantic search. ",
    "Weather in Bangkok today is partly cloudy with a chance of rain.",
    "def fibonacci(n): return n if n < 2 else fibonacci(n-1) + fibonacci(n-2)",
    "การฝังตัว (embedding) คือการแปลงข้อความเป็นเวกเตอร์",
    "The kanban board tracks dispatch jobs across the chaba fleet.",
    "Quantum entanglement allows correlated measurement outcomes.",
]


# ---------- transports ----------

def _post_json(url, payload, timeout):
    req = urllib.request.Request(
        url, data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


def _post_stream_lines(url, payload, timeout):
    """Yield parsed NDJSON/JSONL objects with monotonic timestamps."""
    req = urllib.request.Request(
        url, data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        for raw in r:
            line = raw.decode("utf-8", "replace").strip()
            if not line:
                continue
            try:
                yield time.monotonic(), json.loads(line)
            except json.JSONDecodeError:
                continue


def _ssh_post(url, payload, timeout, stream=False):
    """Pipe payload through ssh+curl; returns parsed JSON (non-stream) or
    an iterator of (ts, obj) for stream:true NDJSON responses."""
    cmd = (f"ssh -o BatchMode=yes -o ConnectTimeout=10 {SSH_HOST} "
           f"curl -sS --max-time {int(timeout)}"
           f"{' -N' if stream else ''} -X POST {url}"
           " -H Content-Type:application/json --data-binary @-")
    proc = subprocess.Popen(cmd, shell=True, stdin=subprocess.PIPE,
                            stdout=subprocess.PIPE, text=True,
                            bufsize=1)
    proc.stdin.write(json.dumps(payload))
    proc.stdin.close()

    if not stream:
        out = proc.stdout.read()
        proc.wait(timeout=timeout + 15)
        # Tolerate stray bytes around the JSON object (observed 2026-12-04:
        # a saturated host returned 'true{...}' — concat of a prior
        # "done":true fragment and the real response).
        i, j = out.find("{"), out.rfind("}")
        if i >= 0 and j > i:
            out = out[i:j + 1]
        return json.loads(out)

    def _gen():
        try:
            for line in proc.stdout:
                line = line.strip()
                if not line:
                    continue
                try:
                    yield time.monotonic(), json.loads(line)
                except json.JSONDecodeError:
                    continue
        finally:
            try:
                proc.wait(timeout=15)
            except Exception:
                proc.kill()
    return _gen()


def _generate(base_url, payload, timeout):
    if SSH_HOST:
        return _ssh_post(base_url.rstrip("/") + "/api/generate",
                         payload, timeout, stream=False)
    return _post_json(base_url.rstrip("/") + "/api/generate", payload, timeout)


def _generate_stream(base_url, payload, timeout):
    if SSH_HOST:
        return _ssh_post(base_url.rstrip("/") + "/api/generate",
                         payload, timeout, stream=True)
    return _post_stream_lines(base_url.rstrip("/") + "/api/generate",
                              payload, timeout)


def _embed(base_url, payload, timeout):
    if SSH_HOST:
        return _ssh_post(base_url.rstrip("/") + "/api/embed", payload, timeout)
    return _post_json(base_url.rstrip("/") + "/api/embed", payload, timeout)


# SSH_HOST is set in main() before any transport call.
SSH_HOST = None


# ---------- probes ----------

def _gen_payload(model, prompt, num_predict):
    return {"model": model, "prompt": prompt, "stream": False,
            "options": {"num_predict": num_predict, "temperature": 0}}


def _one_generate(base_url, model, prompt, num_predict, timeout):
    """Single timed generate; returns per-request metrics dict."""
    t0 = time.monotonic()
    try:
        resp = _generate(base_url, _gen_payload(model, prompt, num_predict),
                         timeout)
        wall = time.monotonic() - t0
        eval_count = resp.get("eval_count") or 0
        eval_ns = resp.get("eval_duration") or 0
        total_ns = resp.get("total_duration") or 0
        prompt_eval_count = resp.get("prompt_eval_count") or 0
        prompt_eval_ns = resp.get("prompt_eval_duration") or 0
        return {
            "ok": True,
            "wall_ms": round(wall * 1000),
            "server_total_ms": round(total_ns / 1e6),
            # client-observed overhead beyond server total (queue at the
            # HTTP layer, ssh handshake, scheduling delay)
            "client_overhead_ms": round(max(0.0, wall * 1000 - total_ns / 1e6)),
            "eval_tokens": eval_count,
            "decode_toks": (round(eval_count / (eval_ns / 1e9), 2)
                            if eval_ns else None),
            "prefill_toks": (round(prompt_eval_count / (prompt_eval_ns / 1e9), 2)
                             if prompt_eval_ns else None),
            "load_ms": round((resp.get("load_duration") or 0) / 1e6),
        }
    except Exception as e:
        return {"ok": False, "wall_ms": round((time.monotonic() - t0) * 1000),
                "error": str(e)[:200]}


def _ttft_probe(base_url, model, prompt, num_predict, timeout):
    """One streamed request to measure first-byte latency."""
    t0 = time.monotonic()
    ttft = None
    last = None
    try:
        for ts, obj in _generate_stream(
                base_url,
                {"model": model, "prompt": prompt, "stream": True,
                 "options": {"num_predict": min(num_predict, 32),
                             "temperature": 0}},
                timeout):
            if ttft is None and obj.get("response"):
                ttft = ts - t0
            last = obj
            if obj.get("done"):
                break
        return {"ok": True,
                "ttft_ms": round((ttft if ttft is not None else
                                  time.monotonic() - t0) * 1000)}
    except Exception as e:
        return {"ok": False, "error": str(e)[:200]}


def run_generate_sweep(base_url, model, levels, runs, num_predict, prompt,
                       timeout):
    result = {"mode": "generate", "model": model, "levels": {}}
    agg = {}
    for n in levels:
        level = {"parallel": n, "runs": []}
        for run in range(runs):
            t0 = time.monotonic()
            with ThreadPoolExecutor(max_workers=n) as ex:
                futs = [ex.submit(_one_generate, base_url, model, prompt,
                                  num_predict, timeout)
                        for _ in range(n)]
                reqs = [f.result() for f in futs]
            batch_wall = time.monotonic() - t0
            ok = [r for r in reqs if r.get("ok")]
            total_tokens = sum(r.get("eval_tokens") or 0 for r in ok)
            level["runs"].append({
                "run": run,
                "batch_wall_ms": round(batch_wall * 1000),
                "requests": reqs,
                "aggregate_decode_toks": (round(total_tokens / batch_wall, 2)
                                           if batch_wall else None),
                "slowest_wall_ms": max((r.get("wall_ms") or 0) for r in reqs),
                "errors": len(reqs) - len(ok),
            })
            agg.setdefault(n, []).append(total_tokens / batch_wall
                                          if batch_wall else 0)
            print(f"  N={n} run{run}: wall={level['runs'][-1]['batch_wall_ms']}ms "
                  f"agg={level['runs'][-1]['aggregate_decode_toks']} tok/s "
                  f"errors={level['runs'][-1]['errors']}", flush=True)
        # TTFT probe once per level (warm)
        level["ttft"] = _ttft_probe(base_url, model, prompt, num_predict,
                                   timeout)
        print(f"  N={n} ttft={level['ttft'].get('ttft_ms')}ms", flush=True)
        result["levels"][str(n)] = level

    # verdict: aggregate scaling vs N=1
    base = (sum(agg.get(1, [0])) / len(agg[1])) if agg.get(1) else 0
    verdict = {"baseline_agg_toks": round(base, 2), "levels": {}}
    for n, vals in agg.items():
        mean = sum(vals) / len(vals) if vals else 0
        ratio = (mean / base) if base else None
        verdict["levels"][str(n)] = {
            "mean_agg_toks": round(mean, 2),
            "scaling_vs_n1": round(ratio, 2) if ratio is not None else None,
            "verdict": ("parallel" if ratio and ratio >= 1.5 else
                        "partial" if ratio and ratio >= 1.15 else
                        "serialized" if ratio is not None else "unknown"),
        }
    result["verdict"] = verdict
    return result


def _one_embed(base_url, model, text, timeout):
    t0 = time.monotonic()
    try:
        resp = _embed(base_url, {"model": model, "input": text}, timeout)
        wall = time.monotonic() - t0
        return {"ok": True, "wall_ms": round(wall * 1000),
                "dims": (len(resp["embeddings"][0])
                         if resp.get("embeddings") else None)}
    except Exception as e:
        return {"ok": False, "wall_ms": round((time.monotonic() - t0) * 1000),
                "error": str(e)[:200]}


def run_embed_probe(base_url, model, runs, timeout, n_inputs,
                    sweep_levels=None, sweep_runs=1):
    inputs = (EMBED_INPUTS * ((n_inputs // len(EMBED_INPUTS)) + 1))[:n_inputs]
    result = {"mode": "embed", "model": model, "runs": []}
    walls = []
    for i in range(runs):
        t0 = time.monotonic()
        try:
            resp = _embed(base_url, {"model": model, "input": inputs}, timeout)
            wall = time.monotonic() - t0
            n_emb = len(resp.get("embeddings") or [])
            rec = {"run": i, "ok": True,
                   "wall_ms": round(wall * 1000),
                   "docs": n_emb,
                   "ms_per_doc": round(wall * 1000 / n_emb, 1) if n_emb else None,
                   "dims": (len(resp["embeddings"][0])
                            if n_emb and resp.get("embeddings") else None)}
        except Exception as e:
            rec = {"run": i, "ok": False, "error": str(e)[:200]}
        result["runs"].append(rec)
        walls.append(rec.get("wall_ms") or 0)
        print(f"  embed run{i}: {rec.get('wall_ms')}ms "
              f"({rec.get('ms_per_doc')}ms/doc)", flush=True)
    ok_walls = sorted(w for w, r in zip(walls, result["runs"]) if r.get("ok"))
    result["summary"] = {
        "median_wall_ms": ok_walls[len(ok_walls) // 2] if ok_walls else None,
        "mean_wall_ms": round(sum(ok_walls) / len(ok_walls), 1) if ok_walls else None,
    }

    # Optional concurrency sweep: N parallel single-doc embeds — the
    # OLLAMA_NUM_PARALLEL surface for embed-only hosts (idc02/idc03).
    if sweep_levels:
        result["concurrent"] = {}
        for n in sweep_levels:
            lvl = {"parallel": n, "runs": []}
            for run in range(sweep_runs):
                t0 = time.monotonic()
                with ThreadPoolExecutor(max_workers=n) as ex:
                    futs = [ex.submit(_one_embed, base_url, model, text,
                                      timeout)
                            for text in inputs[:n]]
                    reqs = [f.result() for f in futs]
                batch_wall = time.monotonic() - t0
                lvl["runs"].append({
                    "run": run,
                    "batch_wall_ms": round(batch_wall * 1000),
                    "requests": reqs,
                    "errors": sum(1 for r in reqs if not r.get("ok")),
                })
                print(f"  embed N={n} run{run}: "
                      f"wall={lvl['runs'][-1]['batch_wall_ms']}ms "
                      f"errors={lvl['runs'][-1]['errors']}", flush=True)
            result["concurrent"][str(n)] = lvl
    return result


def main():
    global SSH_HOST
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--base-url",
                    help="ollama base URL (direct, e.g. tailnet IP:port)")
    ap.add_argument("--ssh",
                    help="ssh host alias — pipes each request via remote "
                         "curl to --base-url (use http://127.0.0.1:11434 "
                         "for loopback-only ollama)")
    ap.add_argument("--model", required=True)
    ap.add_argument("--host-tag", default=os.uname().nodename)
    ap.add_argument("--label", help="filename prefix for the JSON artifact")
    ap.add_argument("--parallel", default="1,2,4",
                    help="comma list of concurrency levels (generate mode)")
    ap.add_argument("--runs", type=int, default=2)
    ap.add_argument("--num-predict", type=int, default=200)
    ap.add_argument("--prompt", default=DEFAULT_PROMPT)
    ap.add_argument("--embed", action="store_true",
                    help="embed batch probe instead of generate sweep")
    ap.add_argument("--embed-inputs", type=int, default=len(EMBED_INPUTS))
    ap.add_argument("--embed-sweep", default="",
                    help="comma list of concurrency levels for concurrent "
                         "single-doc embeds (embed mode; empty = off)")
    ap.add_argument("--timeout", type=int, default=600)
    ap.add_argument("--out", default=str(REPO_REPORTS))
    args = ap.parse_args()

    if args.ssh:
        SSH_HOST = args.ssh
    if not args.base_url:
        ap.error("need --base-url (remote-side URL when --ssh is used)")

    base_url = args.base_url
    if args.embed:
        sweep = ([int(x) for x in args.embed_sweep.split(",") if x.strip()]
                 if args.embed_sweep else None)
        result = run_embed_probe(base_url, args.model, args.runs,
                                 args.timeout, args.embed_inputs,
                                 sweep_levels=sweep, sweep_runs=args.runs)
    else:
        levels = [int(x) for x in args.parallel.split(",") if x.strip()]
        result = run_generate_sweep(base_url, args.model, levels, args.runs,
                                    args.num_predict, args.prompt, args.timeout)

    result.update({
        "host": args.host_tag,
        "base_url": base_url,
        "ssh": args.ssh,
        "at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    })

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d-%H%M%S")
    safe_model = re.sub(r"[^A-Za-z0-9_.-]", "_", args.model)
    safe_host = re.sub(r"[^A-Za-z0-9_.-]", "_", args.host_tag)
    prefix = f"{args.label}-" if args.label else ""
    mode = "embed" if args.embed else "parallel"
    path = out_dir / f"{prefix}ollama-{mode}-{safe_host}-{safe_model}-{ts}.json"
    path.write_text(json.dumps(result, indent=2))
    print(f"  -> {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
