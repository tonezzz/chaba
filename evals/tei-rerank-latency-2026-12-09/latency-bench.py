#!/usr/bin/env python3
"""latency-bench.py — serving-cost bench for card tei-rerank-adoption.

Measures bge-reranker-v2-m3 rerank latency at depths 10/20/30 across
candidate serving legs, and (scores mode) saves FULL depth-30 score
vectors so depth-vs-quality can be rescored offline (depth-score.py)
without re-inference — cross-encoder scores are per-pair independent.

Pool construction is identical to evals/tei-rerank-2026-12-08/
tei-rerank-eval.py (dense top-50 -> pool[:depth], doc text[:1200]).

Arms (TEI /rerank payload {query,texts[]} -> [{index,score}...];
bge-server payload {query,docs[{id,text}]} -> {scores[...]}):

  tei-con01   con01 TEI cpu quadlet        http://100.72.146.39:11441/rerank
  tei-omen    omen  TEI cpu quadlet        http://100.75.102.88:11441/rerank
  bge-server  omen bge-rerank-server.py    http://100.75.102.88:11555/rerank (auth)
  tei-cuda    omen one-off TEI turing GPU  http://100.75.102.88:11443/rerank

Usage:
  latency-bench.py scores  --arm tei-con01 [--only q00,q01]
  latency-bench.py latency --arm tei-con01 --depths 10,20,30 [--only ...]

Outputs under out/ (gitignored): scores-<arm>.json {qid:[s..30]},
lat-scores-<arm>.json, lat-<arm>-d<D>.json {qid:sec}.
"""
import argparse
import json
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
EVAL = HERE.parent / "tei-rerank-2026-12-08"
INP = HERE / "out" / "inputs"
DEPTH_SCORES = 30

ARMS = {
    "tei-con01": ("tei", "http://100.72.146.39:11441/rerank"),
    "tei-omen": ("tei", "http://100.75.102.88:11441/rerank"),
    "bge-server": ("bge", "http://100.75.102.88:11555/rerank"),
    "tei-cuda": ("tei", "http://100.75.102.88:11443/rerank"),
}


def load_token():
    env = INP / "bge-rerank.env"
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


def build_pools():
    queries = [json.loads(l) for l in open(EVAL / "queries50.jsonl")
               if l.strip()]
    hits = json.load(open(INP / "bge-hybrid-hits-20261125-144348.json"))
    pools_new = json.load(open(EVAL / "pools-new.json"))
    text_of = {}
    for l in open(INP / "docs.jsonl"):
        d = json.loads(l)
        if d.get("status") != "retracted":
            text_of[d["id"]] = (d.get("text") or "")[:1200]
    qtext2old = {}
    for l in open(INP / "queries.jsonl"):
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
    return queries, pools, text_of


def relmap():
    queries = [json.loads(l) for l in open(EVAL / "queries50.jsonl")
               if l.strip()]
    qtext2old = {}
    for l in open(INP / "queries.jsonl"):
        q = json.loads(l)
        qtext2old[q["query"]] = q["qid"]
    rel_old = json.load(open(INP / "qrels-bge-hybrid.json"))
    rel_new = json.load(open(EVAL / "qrels-new-th.json"))
    rel = {}
    for q in queries:
        if q.get("new"):
            rel[q["qid"]] = rel_new.get(q["qid"]) or []
        else:
            rel[q["qid"]] = rel_old.get(qtext2old[q["query"]]) or []
    return rel


def call_arm(kind, url, qtext, pool, texts, token):
    if kind == "bge":
        docs = [{"id": i, "text": t} for i, t in zip(pool, texts)]
        d = post(url, {"query": qtext, "docs": docs}, token=token)
        return list(d["scores"])
    d = post(url, {"query": qtext, "texts": texts})
    n = len(texts)
    out = [0.0] * n
    for it in d:
        out[it["index"]] = it["score"]
    return out


def warmup(kind, url, token):
    t0 = time.monotonic()
    if kind == "bge":
        post(url, {"query": "warmup", "docs": [{"id": "x", "text": "warmup doc"}]},
             token=token, timeout=300)
    else:
        post(url, {"query": "warmup", "texts": ["warmup doc"]}, timeout=300)
    return round(time.monotonic() - t0, 3)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["scores", "latency"])
    ap.add_argument("--arm", required=True, choices=list(ARMS))
    ap.add_argument("--depths", default="10,20,30")
    ap.add_argument("--only", default="",
                    help="comma-separated qids (default: judged set)")
    ap.add_argument("--reps", type=int, default=1)
    a = ap.parse_args()

    kind, url = ARMS[a.arm]
    token = load_token() if kind == "bge" else ""
    queries, pools, text_of = build_pools()
    rel = relmap()
    judged = [q["qid"] for q in queries if rel.get(q["qid"])]
    only = set(x for x in a.only.split(",") if x)
    qids = [q for q in judged if not only or q in only]

    out = HERE / "out"
    out.mkdir(parents=True, exist_ok=True)

    print(f"[warmup] {a.arm} {url} ...", flush=True)
    print(f"[warmup] {a.arm} {warmup(kind, url, token)}s", flush=True)

    if a.mode == "scores":
        spath = out / f"scores-{a.arm}.json"
        lpath = out / f"lat-scores-{a.arm}.json"
        scores = json.load(open(spath)) if spath.exists() else {}
        lat = json.load(open(lpath)) if lpath.exists() else {}
        qmap = {q["qid"]: q for q in queries}
        for n, qid in enumerate(qids, 1):
            if qid in scores:
                continue
            q = qmap[qid]
            pool = pools[qid][:DEPTH_SCORES]
            texts = [text_of.get(i, "") for i in pool]
            t0 = time.monotonic()
            try:
                scores[qid] = call_arm(kind, url, q["query"], pool,
                                       texts, token)
            except Exception as e:
                print(f"{n}/{len(qids)} {qid} ERR {e}", flush=True)
                continue
            lat[qid] = round(time.monotonic() - t0, 3)
            json.dump(scores, open(spath, "w"), ensure_ascii=False)
            json.dump(lat, open(lpath, "w"))
            print(f"{n}/{len(qids)} {qid} {a.arm} d{DEPTH_SCORES} "
                  f"{lat[qid]:.1f}s", flush=True)
        print(f"done scores {a.arm}", flush=True)

    else:  # latency
        depths = [int(x) for x in a.depths.split(",")]
        qmap = {q["qid"]: q for q in queries}
        for depth in depths:
            lpath = out / f"lat-{a.arm}-d{depth}.json"
            lat = json.load(open(lpath)) if lpath.exists() else {}
            for rep in range(a.reps):
                for n, qid in enumerate(qids, 1):
                    key = qid if a.reps == 1 else f"{qid}#r{rep}"
                    if key in lat:
                        continue
                    q = qmap[qid]
                    pool = pools[qid][:depth]
                    texts = [text_of.get(i, "") for i in pool]
                    t0 = time.monotonic()
                    try:
                        call_arm(kind, url, q["query"], pool, texts, token)
                    except Exception as e:
                        print(f"d{depth} {n}/{len(qids)} {key} ERR {e}",
                              flush=True)
                        continue
                    lat[key] = round(time.monotonic() - t0, 3)
                    json.dump(lat, open(lpath, "w"))
                    print(f"d{depth} {n}/{len(qids)} {key} {a.arm} "
                          f"{lat[key]:.2f}s", flush=True)
            print(f"done latency {a.arm} d{depth}", flush=True)


if __name__ == "__main__":
    main()
