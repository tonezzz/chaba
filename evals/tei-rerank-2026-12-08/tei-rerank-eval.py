#!/usr/bin/env python3
"""tei-rerank-eval.py — rerank arm runner for card tei-reranker-eval-complete.

Usage: tei-rerank-eval.py --arm <vector|tei-bge|tei-gte|bge-server>

Candidate pool = dense top-50 vector hits (mddb bank, bge-m3 space).
Rerank depth = 30 (serving param; disclosed in report). Metrics use top-10.

Arms:
  vector      — dense score order, no rerank (baseline; instant)
  tei-bge     — TEI bge-reranker-v2-m3        @ con01 :11441 (CPU)
  tei-gte     — TEI gte-multilingual-reranker-base @ con01 :11442 (CPU)
  bge-server  — scripts/ada/bge-rerank-server.py (HF transformers,
                same bge-reranker-v2-m3 weights, CUDA_VISIBLE_DEVICES=-1)
                @ omen :11555 (CPU)

Writes ranks-<arm>.json {qid: [docid,...]} (top-15) and
lat-<arm>.json {qid: seconds} incrementally (resumable).
"""
import argparse
import json
import time
import urllib.request
from pathlib import Path

WORK = Path(__file__).resolve().parent
DEPTH = 30
TOPN = 15
ARMS = {
    "tei-bge": "http://100.72.146.39:11441/rerank",
    "tei-gte": "http://100.72.146.39:11442/rerank",
    "bge-server": "http://100.75.102.88:11555/rerank",
}


def load_token():
    env = WORK / "bge-rerank.env"
    if not env.exists():
        return ""
    for ln in env.read_text().splitlines():
        if ln.startswith("RERANK_AUTH_TOKEN="):
            return ln.split("=", 1)[1].strip()
    return ""


def post(url, payload, token="", timeout=900):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(
        url, data=json.dumps(payload).encode(), headers=headers)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


def scores_teo(d, n):
    if isinstance(d, list):  # TEI: [{"index":i,"score":s},...]
        out = [0.0] * n
        for it in d:
            out[it["index"]] = it["score"]
        return out
    return d.get("scores") or []


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--arm", required=True,
                    choices=["vector"] + list(ARMS))
    ap.add_argument("--only", default="",
                    help="comma-separated qids to run (default all)")
    a = ap.parse_args()

    queries = [json.loads(l) for l in open(WORK / "queries50.jsonl")
               if l.strip()]
    hits = json.load(open(WORK / "bge-hybrid-hits-20261125-144348.json"))
    pools_new = json.load(open(WORK / "pools-new.json"))
    text_of = {}
    for l in open(WORK / "docs.jsonl"):
        d = json.loads(l)
        if d.get("status") != "retracted":
            text_of[d["id"]] = (d.get("text") or "")[:1200]
    qtext2old = {}
    for l in open(WORK / "queries.jsonl"):
        q = json.loads(l)
        qtext2old[q["query"]] = q["qid"]

    pools = {}
    for q in queries:
        qid = q["qid"]
        if qid in pools_new:
            pools[qid] = pools_new[qid]["dense"][:50]
        else:
            old = qtext2old[q["query"]]
            pools[qid] = [i for i, _s in hits[old]["dense"][:50]
                          if i in text_of]

    rpath = WORK / f"ranks-{a.arm}.json"
    lpath = WORK / f"lat-{a.arm}.json"
    ranks = json.load(open(rpath)) if rpath.exists() else {}
    lat = json.load(open(lpath)) if lpath.exists() else {}
    only = set(x for x in a.only.split(",") if x)

    token = load_token() if a.arm == "bge-server" else ""
    url = ARMS.get(a.arm)

    for n, q in enumerate(queries, 1):
        qid = q["qid"]
        if only and qid not in only:
            continue
        if qid in ranks:
            continue
        pool = pools[qid][:DEPTH]
        texts = [text_of.get(i, "") for i in pool]
        if a.arm == "vector":
            ranks[qid] = pool[:TOPN]
            lat[qid] = 0.0
        else:
            t0 = time.monotonic()
            try:
                if a.arm == "bge-server":
                    docs = [{"id": i, "text": t}
                            for i, t in zip(pool, texts)]
                    d = post(url, {"query": q["query"], "docs": docs},
                             token=token)
                    scores = d["scores"]
                else:
                    d = post(url, {"query": q["query"], "texts": texts},
                             timeout=900)
                    scores = scores_teo(d, len(texts))
                order = sorted(range(len(texts)), key=lambda i: -scores[i])
                ranks[qid] = [pool[i] for i in order][:TOPN]
            except Exception as e:
                print(f"{n}/50 {qid} {a.arm} ERR {e} — falling back",
                      flush=True)
                ranks[qid] = pool[:TOPN]
            lat[qid] = round(time.monotonic() - t0, 3)
        json.dump(ranks, open(rpath, "w"), ensure_ascii=False)
        json.dump(lat, open(lpath, "w"))
        print(f"{n}/50 {qid} {a.arm} {lat[qid]:.1f}s", flush=True)
    print(f"done {a.arm}")


if __name__ == "__main__":
    main()
