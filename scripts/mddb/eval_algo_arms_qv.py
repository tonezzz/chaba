#!/usr/bin/env python3
"""mddb vector-algorithm A/B eval — queryVector edition (MEM-3645 follow-up).

The /v1/eval endpoint embeds every query once per vector-touching config
(5 embeds/query/run), and the ollama embed proxy is flaky (15s server-side
timeout vs multi-second upstream latency). bge-m3 has no task prefix, so a
vector embedded externally via /api/embed is bit-identical to what mddb's
OllamaProvider produces for RoleQuery — verified in
services/mddbd/internal/embedding/embedding_ollama.go.

This driver therefore:
  1. embeds each golden query ONCE (cached to embeddings.json),
  2. runs /v1/vector-search?queryVector=... per algo — no server-side embed,
  3. scores recall@k / nDCG@k / MRR locally, replicating scoreQuery()
     (exact key match, grade 1 per expected key),
  4. runs fts via /v1/eval fts-only (no embed needed) and hybrid once as a
     reference arm,
  5. derives the drift pass (top-k Jaccard + score deltas vs flat) from the
     same per-query results — no extra calls.

Usage:
  python3 eval_algo_arms_qv.py --base http://100.72.146.39:11123/v1 \
      --golden data/mddb-algo-eval/golden.json --out data/mddb-algo-eval/qv1 \
      --embed-url http://100.102.134.91:11436 --reps 3
"""
import argparse
import json
import math
import sys
import time
import urllib.request
import urllib.error
from pathlib import Path

EMBED_MODEL = "bge-m3"


def post(url, payload, timeout=600, retries=3, tag=""):
    data = json.dumps(payload).encode()
    req = urllib.request.Request(url, data=data, method="POST",
                                 headers={"Content-Type": "application/json"})
    last = None
    for attempt in range(retries + 1):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read())
        except urllib.error.HTTPError as e:
            body = e.read()[:300]
            return {"error": f"http {e.code}: {body.decode(errors='replace')}"}
        except Exception as e:
            last = e
            if attempt < retries:
                time.sleep(4 * (attempt + 1))
    return {"error": f"{tag}{last}"}


def embed_query(embed_url, text, cache_path, retries=10):
    """Embed one query via the ollama proxy; cache vectors to disk."""
    cache = {}
    if cache_path.exists():
        cache = json.loads(cache_path.read_text())
    if text in cache:
        return cache[text]
    payload = {"model": EMBED_MODEL, "input": text}
    last = None
    for attempt in range(retries):
        try:
            req = urllib.request.Request(
                f"{embed_url}/api/embed", data=json.dumps(payload).encode(),
                method="POST", headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=90) as resp:
                d = json.loads(resp.read())
            vec = d["embeddings"][0]
            cache[text] = vec
            cache_path.write_text(json.dumps(cache))
            return vec
        except Exception as e:
            last = e
            print(f"    embed attempt {attempt+1} failed: {e}", flush=True)
            time.sleep(min(10 * (attempt + 1), 60))
    raise RuntimeError(f"embed failed after {retries} tries: {last}")


def score_query(expected, grades, returned, k):
    """Replica of mddb eval.go scoreQuery: exact key match, grade=1 default."""
    returned = returned[:k]
    grade = lambda key: grades.get(key, 1 if key in expected else 0)
    found, dcg, rr = 0, 0.0, 0.0
    for i, key in enumerate(returned):
        g = grade(key)
        if g > 0:
            found += 1
            if rr == 0:
                rr = 1 / (i + 1)
        dcg += (2 ** g - 1) / math.log2(i + 2)
    ideal = sorted((grade(key) for key in expected), reverse=True)
    idcg = sum((2 ** g - 1) / math.log2(i + 2)
               for i, g in enumerate(ideal[:min(len(ideal), k)]))
    return {
        "recall": found / len(expected) if expected else 0,
        "ndcg": dcg / idcg if idcg > 0 else 0,
        "rr": rr,
        "returned": returned,
    }


def dedupe(keys):
    seen, out = set(), []
    for k in keys:
        if k and k not in seen:
            seen.add(k)
            out.append(k)
    return out


def vector_search(base, coll, vec, algo, k):
    payload = {"collection": coll, "queryVector": vec, "k": k,
               "algorithm": algo}
    res = post(f"{base}/vector-search", payload, timeout=120, retries=4,
               tag=f"vs {algo} ")
    if res.get("error"):
        return {"error": res["error"], "keys": [], "scored": []}
    results = res.get("results") or []
    keys = dedupe([(r.get("document") or {}).get("key") for r in results])
    scored = [{"key": (r.get("document") or {}).get("key"),
               "score": r.get("score")} for r in results]
    return {"keys": keys, "scored": scored, "total": res.get("total")}


def eval_fts(base, coll, queries, k):
    """fts-only eval — no embeddings involved."""
    payload = {"collection": coll, "k": k,
               "configs": [{"name": "fts/bm25", "searchType": "fts",
                            "algorithm": "bm25"}],
               "queries": queries, "details": True}
    return post(f"{base}/eval", payload, timeout=300, retries=3, tag="eval-fts ")


def eval_hybrid_once(base, coll, queries, k):
    """hybrid reference arm, one rep — embeds server-side (flaky), so retry
    while every returned config carries an embed-flavoured error."""
    payload = {"collection": coll, "k": k,
               "configs": [{"name": "hybrid", "searchType": "hybrid"}],
               "queries": queries, "details": True}
    embed_err = ("embed", "deadline", "timeout", "no upstream")
    for attempt in range(6):
        res = post(f"{base}/eval", payload, timeout=600, retries=2,
                   tag="eval-hybrid ")
        results = res.get("results") or []
        errs = [str(r.get("error", "")) for r in results]
        if res.get("error") or not results:
            time.sleep(20 * (attempt + 1))
            continue
        if all(any(s in e.lower() for s in embed_err) for e in errs if e) \
                and any(errs):
            print(f"  hybrid {coll}: embed-failed, retry {attempt+1}",
                  flush=True)
            time.sleep(20 * (attempt + 1))
            continue
        return res
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://100.72.146.39:11123/v1")
    ap.add_argument("--golden", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--embed-url", default="http://100.102.134.91:11436")
    ap.add_argument("--k", type=int, default=10)
    ap.add_argument("--algos", default="flat,sq,sq4,bq")
    ap.add_argument("--reps", type=int, default=3)
    ap.add_argument("--skip-hybrid", action="store_true")
    args = ap.parse_args()

    golden = json.loads(Path(args.golden).read_text())
    outdir = Path(args.out)
    outdir.mkdir(parents=True, exist_ok=True)
    emb_path = outdir / "embeddings.json"

    # 1. embed every unique query once
    all_queries = {q["query"]: q for coll in golden.values() for q in coll}
    print(f"embedding {len(all_queries)} unique queries", flush=True)
    vecs = {}
    for i, text in enumerate(all_queries):
        vecs[text] = embed_query(args.embed_url, text, emb_path)
        print(f"  embed {i+1}/{len(all_queries)} dims={len(vecs[text])}",
              flush=True)

    algos = args.algos.split(",")
    summary = []

    for rep in range(args.reps):
        for coll, queries in golden.items():
            print(f"== rep{rep} {coll} ({len(queries)} queries)", flush=True)
            # vector arms via queryVector
            per_q = {a: [] for a in algos}
            drift_rows = []
            for q in queries:
                qid = q.get("id", q["query"][:40])
                expected = q.get("expectedKeys", [])
                grades = q.get("grades") or {}
                row = {"id": qid, "query": q["query"], "algos": {}}
                for algo in algos:
                    r = vector_search(args.base, coll, vecs[q["query"]],
                                      algo, args.k)
                    if r.get("error"):
                        row["algos"][algo] = {"error": r["error"]}
                        continue
                    s = score_query(expected, grades, r["keys"], args.k)
                    row["algos"][algo] = {
                        "recall": round(s["recall"], 4),
                        "ndcg": round(s["ndcg"], 4),
                        "rr": round(s["rr"], 4),
                        "returned": s["returned"],
                        "top": r["scored"][:args.k],
                        "total": r.get("total"),
                    }
                    per_q[algo].append(s)
                # drift vs flat
                flat_keys = set(row["algos"].get("flat", {}).get("returned", []))
                flat_scores = {h["key"]: h["score"]
                               for h in row["algos"].get("flat", {}).get("top", [])}
                for algo in algos:
                    if algo == "flat" or algo not in row["algos"]:
                        continue
                    a = row["algos"][algo]
                    if "returned" not in a:
                        continue
                    keys = set(a["returned"])
                    union = len(flat_keys | keys) or 1
                    jac = round(len(flat_keys & keys) / union, 4)
                    deltas = [abs(h["score"] - flat_scores[h["key"]])
                              for h in a.get("top", [])
                              if h["key"] in flat_scores
                              and h["score"] is not None
                              and flat_scores[h["key"]] is not None]
                    a["jaccard_vs_flat"] = jac
                    a["mean_abs_score_delta"] = (round(sum(deltas) / len(deltas), 5)
                                                 if deltas else None)
                drift_rows.append(row)
                tag = " ".join(
                    f"{algo}:r={row['algos'][algo].get('recall','ERR')}"
                    for algo in algos)
                print(f"  {qid}: {tag}", flush=True)

            # aggregate per algo
            coll_res = {"collection": coll, "rep": rep, "k": args.k,
                        "queries": len(queries), "perQuery": drift_rows,
                        "algorithms": {}}
            for algo in algos:
                scores = per_q[algo]
                n = len(scores) or 1
                coll_res["algorithms"][algo] = {
                    "recallAtK": round(sum(s["recall"] for s in scores) / n, 4),
                    "ndcgAtK": round(sum(s["ndcg"] for s in scores) / n, 4),
                    "mrr": round(sum(s["rr"] for s in scores) / n, 4),
                    "queries": len(scores),
                }
            (outdir / f"eval-qv-r{rep}-{coll}.json").write_text(
                json.dumps(coll_res, indent=1))
            summary.append(coll_res)
            for algo, m in coll_res["algorithms"].items():
                print(f"  >> {algo:5s} r@{args.k}={m['recallAtK']} "
                      f"ndcg={m['ndcgAtK']} mrr={m['mrr']}", flush=True)

        # fts reference (no embed) — once per rep
        for coll, queries in golden.items():
            res = eval_fts(args.base, coll, queries, args.k)
            (outdir / f"eval-fts-r{rep}-{coll}.json").write_text(
                json.dumps(res, indent=1))
            for r in res.get("results", []):
                print(f"  fts {coll} r{rep}: recallAtK={r.get('recallAtK')} "
                      f"err={r.get('error')}", flush=True)

        # hybrid reference — rep0 only (embeds server-side)
        if rep == 0 and not args.skip_hybrid:
            for coll, queries in golden.items():
                res = eval_hybrid_once(args.base, coll, queries, args.k)
                (outdir / f"eval-hybrid-r0-{coll}.json").write_text(
                    json.dumps(res, indent=1))
                for r in res.get("results", []):
                    print(f"  hybrid {coll}: recallAtK={r.get('recallAtK')} "
                          f"err={r.get('error')}", flush=True)

        (outdir / "summary.json").write_text(json.dumps(summary, indent=1))


if __name__ == "__main__":
    main()
