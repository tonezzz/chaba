#!/usr/bin/env python3
"""tei-vs-ollama-eval.py — TEI vs Ollama bge-m3 parity + perf eval.

Card tei-hf-serving-eval (bench/eval only — does NOT touch embed-pool
upstreams, mddb or LiteLLM config). Designed to run ON tony-omen where
both backends are local:

  ollama : http://127.0.0.1:11434/api/embed      (bge-m3:latest, GPU)
  tei    : http://100.75.102.88:11439/embed      (cpu-1.10.1, CPU)
  tei-cuda: http://100.75.102.88:11440/embed     (turing-1.10.1, GPU — optional)

Corpus: real MDDB docs — ada-cms-pages + chaba-lessons (:11027 content
plane; :11023 chaba-lessons is parked pre-split residue) +
ada-ha-scenario-reports (:11025 ops plane — the live side; :11023 only
keeps pre-split history).
Thai slice guaranteed by unicode-range filter. Vectors are cached to
<out>.vecs.json so parity/perf phases can rerun without re-embedding.

Usage:
  python3 tei-vs-ollama-eval.py corpus --out /tmp/tei-eval.json
  python3 tei-vs-ollama-eval.py embed  --out /tmp/tei-eval.json --backends ollama,tei-cpu[,tei-cuda]
  python3 tei-vs-ollama-eval.py parity --out /tmp/tei-eval.json
  python3 tei-vs-ollama-eval.py perf   --out /tmp/tei-eval.json --backends ollama,tei-cpu
  python3 tei-vs-ollama-eval.py all    --out /tmp/tei-eval.json
"""
import json
import math
import os
import random
import re
import statistics
import subprocess
import sys
import time
import urllib.request

MDDB_CMS = os.environ.get("MDDB_CMS", "http://100.102.134.91:11027/v1")
MDDB_MAIN = os.environ.get("MDDB_MAIN", "http://100.102.134.91:11023/v1")
MDDB_OPS = os.environ.get("MDDB_OPS_URL", "http://100.123.163.11:11025/v1")
OLLAMA = os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434")
OLLAMA_MODEL = os.environ.get("OLLAMA_MODEL", "bge-m3:latest")
BACKENDS = {
    "ollama":    {"embed": f"{OLLAMA}/api/embed",
                  "kind": "ollama"},
    "tei-cpu":   {"embed": "http://100.75.102.88:11439/embed",
                  "kind": "tei"},
    "tei-cuda":  {"embed": "http://100.75.102.88:11440/embed",
                  "kind": "tei"},
}
N_DOCS = int(os.environ.get("N_DOCS", "420"))
N_THAI = int(os.environ.get("N_THAI", "120"))
MIN_CHARS, MAX_CHARS = 200, 4000
THAI_RE = re.compile(r"[ก-๙]")


def http_json(url, payload, timeout=120.0):
    req = urllib.request.Request(
        url, data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


def fetch_collection(base, coll, limit):
    try:
        data = http_json(f"{base}/search",
                         {"collection": coll, "limit": limit}, timeout=30)
    except Exception as e:
        print(f"  ! {base}/{coll}: {e}", file=sys.stderr)
        return []
    return data if isinstance(data, list) else []


def thai_ratio(text):
    th = len(THAI_RE.findall(text))
    letters = len(re.findall(r"[A-Za-zก-๙]", text)) or 1
    return th / letters


def build_corpus():
    """Return list of {key, lang_hint, thai, text}. Thai slice guaranteed."""
    docs = []
    seen = set()
    for base, coll, lim in [
        (MDDB_CMS, "ada-cms-pages", 700),
        (MDDB_MAIN, "ada-cms-pages", 300),
        (MDDB_CMS, "chaba-lessons", 300),
        (MDDB_OPS, "ada-ha-scenario-reports", 200),
    ]:
        for d in fetch_collection(base, coll, lim):
            key = f"{coll}:{d.get('key','?')}:{d.get('lang','?')}"
            if key in seen:
                continue
            text = (d.get("contentMd") or d.get("content") or "").strip()
            if not (MIN_CHARS <= len(text) <= MAX_CHARS):
                continue
            seen.add(key)
            mlang = (d.get("meta") or {}).get("lang")
            if isinstance(mlang, list):
                mlang = mlang[0] if mlang else "?"
            docs.append({
                "key": key,
                "lang": d.get("lang") or mlang or "?",
                "thai_ratio": round(thai_ratio(text), 3),
                "text": text[:MAX_CHARS],
            })
    thai = [d for d in docs if d["thai_ratio"] >= 0.15 or d["lang"] == "th"]
    thai_ids = {id(d) for d in thai}
    rest = [d for d in docs if id(d) not in thai_ids]
    random.Random(42).shuffle(thai)
    random.Random(42).shuffle(rest)
    picked = thai[:N_THAI] + rest[:max(0, N_DOCS - min(N_THAI, len(thai)))]
    random.Random(42).shuffle(picked)
    print(f"corpus pool={len(docs)} thai_available={len(thai)} "
          f"picked={len(picked)} (thai={sum(1 for d in picked if d['thai_ratio']>=0.15 or d['lang']=='th')})")
    return picked


def embed_ollama(texts):
    """Ollama /api/embed — input list -> embeddings list."""
    data = http_json(f"{OLLAMA}/api/embed",
                     {"model": OLLAMA_MODEL, "input": texts}, timeout=600)
    return [e for e in data["embeddings"]]


def embed_tei(url, texts):
    """TEI /embed — inputs list -> list of vectors."""
    return http_json(url, {"inputs": texts}, timeout=600)


def embed_batch(backend, texts):
    spec = BACKENDS[backend]
    if spec["kind"] == "ollama":
        return embed_ollama(texts)
    return embed_tei(spec["embed"], texts)


def load_json(path, default):
    try:
        return json.load(open(path))
    except Exception:
        return default


def save_json(path, obj):
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(obj, f)
    os.replace(tmp, path)


def cmd_corpus(out):
    docs = build_corpus()
    state = load_json(out, {})
    state["corpus"] = docs
    state.setdefault("meta", {})["corpus_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    save_json(out, state)
    print(f"saved {len(docs)} docs -> {out}")


def cmd_embed(out, backends):
    state = load_json(out, {})
    docs = state.get("corpus") or cmd_corpus_and_return(out)
    vecs = state.setdefault("vecs", {})
    for be in backends:
        if be not in BACKENDS:
            print(f"unknown backend {be}", file=sys.stderr); continue
        url = BACKENDS[be]["embed"]
        # warmup
        try:
            embed_batch(be, [docs[0]["text"]])
        except Exception as e:
            print(f"{be}: warmup failed: {e}", file=sys.stderr); continue
        t0 = time.time()
        done = 0
        # resume: skip docs this backend already has vectors for
        have = vecs.setdefault(be, {})
        todo = [d for d in docs if d["key"] not in have]
        print(f"{be}: {len(have)} cached, {len(todo)} to embed", flush=True)
        # batched embeds — parity needs vectors not per-doc latency;
        # single-doc latency is measured separately in the perf phase.
        # Batch 8 keeps TEI-CPU ONNX (max_batch_requests=8, 16k tokens)
        # comfortably inside one forward pass and bounds ORT arena growth.
        BS = 8
        for i in range(0, len(todo), BS):
            chunk = todo[i:i + BS]
            try:
                vs = embed_batch(be, [d["text"] for d in chunk])
            except Exception as e:
                print(f"{be}: batch @doc {i} failed: {e}", file=sys.stderr)
                # fall back to per-doc for this chunk
                for d in chunk:
                    try:
                        v = embed_batch(be, [d["text"]])[0]
                        have[d["key"]] = v
                    except Exception as e2:
                        print(f"{be}: doc {d['key']} failed: {e2}", file=sys.stderr)
                done += len(chunk)
                continue
            for d, v in zip(chunk, vs):
                have[d["key"]] = v
            done += len(chunk)
            if done % 40 == 0 or done == len(todo):
                save_json(out, state)
                print(f"{be}: {done}/{len(todo)} (+{len(have)} cached) "
                      f"({time.time()-t0:.0f}s)", flush=True)
        save_json(out, state)
        print(f"{be}: embedded {done} docs in {time.time()-t0:.0f}s "
              f"(total {len(have)})")


def cmd_corpus_and_return(out):
    docs = build_corpus()
    state = load_json(out, {})
    state["corpus"] = docs
    save_json(out, state)
    return docs


def cos(a, b):
    dot = na = nb = 0.0
    for x, y in zip(a, b):
        dot += x * y; na += x * x; nb += y * y
    return dot / (math.sqrt(na) * math.sqrt(nb)) if na and nb else 0.0


def pct(xs, p):
    if not xs: return None
    xs = sorted(xs)
    k = min(len(xs) - 1, max(0, int(math.ceil(p / 100 * len(xs))) - 1))
    return xs[k]


def cmd_parity(out):
    state = load_json(out, {})
    docs = state.get("corpus") or []
    vecs = state.get("vecs") or {}
    if "ollama" not in vecs or "tei-cpu" not in vecs:
        sys.exit("need vecs for ollama + tei-cpu — run embed phase first")
    pairs = []
    for d in docs:
        k = d["key"]
        if k in vecs["ollama"] and k in vecs["tei-cpu"]:
            pairs.append((d, cos(vecs["ollama"][k], vecs["tei-cpu"][k])))
    allc = [c for _, c in pairs]
    thai = [c for d, c in pairs if d["thai_ratio"] >= 0.15 or d["lang"] == "th"]
    eng = [c for d, c in pairs if not (d["thai_ratio"] >= 0.15 or d["lang"] == "th")]
    rep = {
        "pairs": len(pairs),
        "cosine_all": {"min": round(min(allc), 6), "p50": round(pct(allc, 50), 6),
                       "p99": round(pct(allc, 99), 6), "mean": round(statistics.fmean(allc), 6)},
        "cosine_thai": {"min": round(min(thai), 6), "p50": round(pct(thai, 50), 6),
                        "n": len(thai)} if thai else None,
        "cosine_en": {"min": round(min(eng), 6), "p50": round(pct(eng, 50), 6),
                      "n": len(eng)} if eng else None,
        "worst5": sorted(pairs, key=lambda x: x[1])[:5],
    }
    rep["worst5"] = [{"key": d["key"], "cos": round(c, 6),
                      "thai_ratio": d["thai_ratio"]} for d, c in rep["worst5"]]
    state.setdefault("results", {})["parity_cpu"] = rep
    save_json(out, state)
    print(json.dumps(rep, indent=2))
    if "tei-cuda" in vecs:
        pairs_c = [(d, cos(vecs["ollama"][d["key"]], vecs["tei-cuda"][d["key"]]))
                   for d in docs if d["key"] in vecs["ollama"] and d["key"] in vecs["tei-cuda"]]
        cc = [c for _, c in pairs_c]
        rep_c = {"pairs": len(pairs_c),
                 "cosine_all": {"min": round(min(cc), 6), "p50": round(pct(cc, 50), 6),
                                "mean": round(statistics.fmean(cc), 6)}}
        state["results"]["parity_cuda"] = rep_c
        save_json(out, state)
        print("cuda vs ollama:", json.dumps(rep_c))


def rss_bytes(pattern):
    """pattern -> summed RSS of matching processes (host /proc)."""
    total = 0
    for pid in os.listdir("/proc"):
        if not pid.isdigit():
            continue
        try:
            with open(f"/proc/{pid}/cmdline", "rb") as f:
                cmd = f.read().decode(errors="replace")
            if pattern in cmd:
                with open(f"/proc/{pid}/status") as f:
                    for line in f:
                        if line.startswith("VmRSS:"):
                            total += int(line.split()[1]) * 1024
        except Exception:
            pass
    return total


def podman_mem_gb(container):
    """Container memory usage via podman stats (rootless, same host)."""
    try:
        out = subprocess.check_output(
            ["podman", "stats", container, "--no-stream",
             "--format", "{{.MemUsage}}"], timeout=15, text=True)
        # "2.027GB / 32.78GB" -> take first field
        return round(float(out.split()[0].rstrip("GB")) , 2) \
            if "GB" in out.split()[0] else None
    except Exception:
        return None


def mem_snapshot():
    snap = {"ollama_rss_gb": round(rss_bytes("ollama") / 2**30, 2)}
    for name, ctr in [("tei_cpu", "tei-embed-bge-m3"),
                      ("tei_cuda", "tei-embed-bge-m3-cuda"),
                      ("tei_rerank_bge", "tei-rerank-bge"),
                      ("tei_rerank_gte", "tei-rerank-gte")]:
        snap[f"{name}_mem_gb"] = podman_mem_gb(ctr)
    return snap


def cmd_perf(out, backends, n_single=None):
    n_single = n_single or int(os.environ.get("N_SINGLE", "40"))
    state = load_json(out, {})
    docs = state.get("corpus") or []
    if not docs:
        sys.exit("no corpus")
    res = state.setdefault("results", {}).setdefault("perf", {})
    texts = [d["text"] for d in docs]
    sample = texts[:n_single]
    for be in backends:
        spec = BACKENDS.get(be)
        if not spec:
            print(f"unknown backend {be}", file=sys.stderr); continue
        try:
            embed_batch(be, [texts[0]])  # warm
        except Exception as e:
            print(f"{be} warmup failed: {e}", file=sys.stderr); continue
        # single-embed latency (failures recorded, not fatal)
        lat, fails = [], 0
        for t in sample:
            t0 = time.time()
            try:
                embed_batch(be, [t])
                lat.append(time.time() - t0)
            except Exception as e:
                fails += 1
                print(f"{be}: single fail ({str(e)[:60]})", file=sys.stderr)
        # batch throughput at 32 and 100
        thr = {}
        for bs in (32, 100):
            batches = [texts[i:i + bs] for i in range(0, min(len(texts), bs * 3), bs)]
            times, bfails = [], 0
            for b in batches:
                t0 = time.time()
                try:
                    embed_batch(be, b)
                    times.append(time.time() - t0)
                except Exception as e:
                    bfails += 1
                    print(f"{be}: batch{bs} fail ({str(e)[:60]})",
                          file=sys.stderr)
            tot_docs = sum(len(b) for b in batches) - bfails * bs
            thr[f"batch_{bs}"] = {
                "docs": tot_docs,
                "batches_ok": len(times), "batches_failed": bfails,
                "seconds": round(sum(times), 2),
                "docs_per_s": round(tot_docs / sum(times), 2) if sum(times) else None,
                "batch_p50_s": round(pct(times, 50), 3) if times else None,
                "batch_p95_s": round(pct(times, 95), 3) if times else None,
            }
        res[be] = {
            "single_p50_ms": round(pct(lat, 50) * 1000) if lat else None,
            "single_p95_ms": round(pct(lat, 95) * 1000) if lat else None,
            "single_mean_ms": round(statistics.fmean(lat) * 1000) if lat else None,
            "n_single": len(lat), "single_failures": fails,
            "throughput": thr,
            "mem": mem_snapshot(),
        }
        save_json(out, state)
        print(f"{be}: p50={res[be]['single_p50_ms']}ms p95={res[be]['single_p95_ms']}ms "
              f"b32={thr['batch_32']['docs_per_s']}/s b100={thr['batch_100']['docs_per_s']}/s")


def main():
    args = sys.argv[1:]
    if not args:
        sys.exit(__doc__)
    phase = args[0]
    out = "/tmp/tei-eval.json"
    backends = ["ollama", "tei-cpu"]
    if "--out" in args:
        out = args[args.index("--out") + 1]
    if "--backends" in args:
        backends = args[args.index("--backends") + 1].split(",")
    if phase == "corpus":
        cmd_corpus(out)
    elif phase == "embed":
        cmd_embed(out, backends)
    elif phase == "parity":
        cmd_parity(out)
    elif phase == "perf":
        cmd_perf(out, backends)
    elif phase == "all":
        cmd_corpus(out)
        cmd_embed(out, backends)
        cmd_parity(out)
        cmd_perf(out, backends)
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
