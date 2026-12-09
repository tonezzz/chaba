#!/usr/bin/env python3
"""tei-rerank-eval.py — Phase C: TEI cross-encoder rerank eval vs dense baseline.

Card tei-hf-serving-eval. Runs wherever /tmp/embedeval lives (idc03):
judged qrels + dense top-50 pools from the 2026-11 bge-hybrid run, doc
texts from docs.jsonl. Rerank candidates served by TEI containers on
tony-omen over tailnet (bench-only, NOT wired into LiteLLM/mddb).

  python3 tei-rerank-eval.py --rerank http://100.75.102.88:11441 \
      --name bge-reranker-v2-m3 --out /tmp/tei-rerank-bge.json

Metrics per arm: nDCG@10, MRR, P@5 vs qrels-bge-hybrid.json; EN/TH split;
per-query rerank latency p50/p95. Baseline arm = dense pool order.
"""
import json
import math
import statistics
import sys
import time
import urllib.request

WORK = "/tmp/embedeval"
QUERIES = f"{WORK}/queries.jsonl"
DOCS = f"{WORK}/docs.jsonl"
HITS = f"{WORK}/out/bge-hybrid-hits-20261125-144348.json"
QRELS = f"{WORK}/qrels-bge-hybrid.json"
POOL_K = 50
TEXT_CHARS = 900          # matches bge-rerank-eval.py truncation
RERANK_BATCH = 32         # TEI max_client_batch_size default = 32 texts/call


def jlines(p):
    return [json.loads(x) for x in open(p) if x.strip()]


def http_json(url, payload, timeout=300):
    req = urllib.request.Request(
        url, data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


def dcg(rels, k):
    return sum(rel / math.log2(i + 2) for i, rel in enumerate(rels[:k]))


def ndcg(ranked_ids, relset, k=10):
    rels = [1 if i in relset else 0 for i in ranked_ids]
    ideal = sorted(rels, reverse=True)
    idcg = dcg(ideal, k)
    return dcg(rels, k) / idcg if idcg else 0.0


def metrics(ranks, rel, queries):
    """ranks: qid -> ordered doc ids. rel: qid -> [rel ids]."""
    nd, mrr, p5, n = [], [], [], 0
    for q in queries:
        qid = q["qid"]
        relset = set(rel.get(qid) or [])
        if not relset:
            continue
        got = ranks.get(qid) or []
        n += 1
        nd.append(ndcg(got, relset, 10))
        first = next((i + 1 for i, x in enumerate(got) if x in relset), None)
        mrr.append(1.0 / first if first else 0.0)
        p5.append(len(set(got[:5]) & relset) / 5.0)
    return {"n": n,
            "ndcg@10": round(statistics.fmean(nd), 4) if nd else None,
            "mrr": round(statistics.fmean(mrr), 4) if mrr else None,
            "p@5": round(statistics.fmean(p5), 4) if p5 else None}


def main():
    args = sys.argv[1:]
    rerank_url = name = out = None
    for i, a in enumerate(args):
        if a == "--rerank":
            rerank_url = args[i + 1]
        elif a == "--name":
            name = args[i + 1]
        elif a == "--out":
            out = args[i + 1]
    if not rerank_url or not name:
        sys.exit(__doc__)
    out = out or f"/tmp/tei-rerank-{name}.json"

    queries = jlines(QUERIES)
    rel = json.load(open(QRELS))
    hits = json.load(open(HITS))
    eval_ids = {d["id"] for d in jlines(DOCS) if d.get("status") != "retracted"}
    text_of = {d["id"]: (d.get("text") or "") for d in jlines(DOCS)}

    # baseline ranks = dense pool order (top-50)
    base_ranks, pools = {}, {}
    for q in queries:
        qid = q["qid"]
        pool = [i for i, _s in (hits.get(qid) or {}).get("dense", [])[:POOL_K]
                if i in eval_ids]
        pools[qid] = pool
        base_ranks[qid] = pool

    # rerank each pool through TEI /rerank
    rerank_ranks, lat = {}, []
    errors = []
    for n, q in enumerate(queries, 1):
        pool = pools.get(q["qid"]) or []
        if not pool:
            continue
        texts = [text_of.get(i, "")[:TEXT_CHARS] for i in pool]
        t0 = time.monotonic()
        try:
            # TEI native /rerank: {"query": str, "texts": [...]} ->
            # [{"index": i, "score": s}, ...]; chunk to max_client_batch_size
            scored_pairs = []
            for off in range(0, len(texts), RERANK_BATCH):
                chunk = texts[off:off + RERANK_BATCH]
                resp = http_json(f"{rerank_url}/rerank",
                                 {"query": q["query"], "texts": chunk})
                scored_pairs += [(off + r["index"], r["score"])
                                 for r in resp]
            scored_pairs.sort(key=lambda x: -x[1])
            rerank_ranks[q["qid"]] = [pool[i] for i, _s in scored_pairs]
        except Exception as e:
            errors.append({"qid": q["qid"], "err": str(e)[:200]})
            rerank_ranks[q["qid"]] = pool  # degrade to baseline
        lat.append(time.monotonic() - t0)
        # checkpoint partial ranks so a time-boxed run keeps its work
        with open(out + ".partial", "w") as pf:
            json.dump({"reranker": name, "done": n,
                       "rerank_ranks": rerank_ranks,
                       "latency_s": lat}, pf)
        if n % 10 == 0:
            print(f"{n}/{len(queries)} {q['qid']} "
                  f"p50sofar={statistics.median(lat):.2f}s", flush=True)

    rep = {"run": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
           "reranker": name, "rerank_url": rerank_url,
           "pool_k": POOL_K, "text_chars": TEXT_CHARS,
           "queries": len(queries),
           "rerank_latency_s": {
               "p50": round(statistics.median(lat), 3),
               "p95": round(sorted(lat)[int(len(lat) * 0.95) - 1], 3),
               "mean": round(statistics.fmean(lat), 3)},
           "errors": errors[:10], "n_errors": len(errors),
           "arms": {}}
    for label, subset in [("overall", queries),
                          ("english", [q for q in queries if q["lang"] == "en"]),
                          ("thai", [q for q in queries if q["lang"] == "th"])]:
        rep["arms"][label] = {
            "dense_baseline": metrics(base_ranks, rel, subset),
            f"rerank_{name}": metrics(rerank_ranks, rel, subset),
        }
    with open(out, "w") as f:
        json.dump(rep, f, indent=2)
    print(json.dumps(rep["arms"], indent=2))
    print(f"latency p50={rep['rerank_latency_s']['p50']}s "
          f"p95={rep['rerank_latency_s']['p95']}s errors={len(errors)}")
    print(f"-> {out}")


if __name__ == "__main__":
    main()
