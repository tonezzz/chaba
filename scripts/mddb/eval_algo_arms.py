#!/usr/bin/env python3
"""mddb vector-algorithm A/B eval — MEM-3645 / card mddb-ops-plane-sq4-bq.

Runs /v1/eval per collection x config on a given mddb base URL, plus an
optional drift pass (/v1/vector-search top-10 Jaccard + score deltas vs flat).

Usage:
  python3 eval_algo_arms.py --base http://100.72.146.39:11123/v1 \
      --golden data/mddb-algo-eval/golden.json --out data/mddb-algo-eval/run1
"""
import argparse
import json
import sys
import time
import urllib.request
import urllib.error
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]


def req(method, base, path, payload=None, timeout=600, retries=3):
    data = json.dumps(payload).encode() if payload is not None else None
    r = urllib.request.Request(f"{base}{path}", data=data, method=method,
                               headers={"Content-Type": "application/json"})
    last = None
    for attempt in range(retries + 1):
        try:
            with urllib.request.urlopen(r, timeout=timeout) as resp:
                return json.loads(resp.read())
        except urllib.error.HTTPError as e:
            body = e.read()[:400]
            print(f"  HTTP {e.code}: {body}", file=sys.stderr)
            return {"error": f"http {e.code}: {body.decode(errors='replace')}"}
        except Exception as e:
            last = e
            if attempt < retries:
                time.sleep(5 * (attempt + 1))
                continue
            print(f"  ERR after retries: {e}", file=sys.stderr)
            return {"error": str(e)}
    return {"error": str(last)}


EMBED_ERR = ("embed", "deadline", "timeout", "context deadline", "no upstream")


def eval_collection(base, coll, queries, k, configs, chunk, embed_retries=4):
    """One /v1/eval call per chunk carrying ALL configs — the server embeds
    each query once and reuses the vector across configs (embed fleet is
    flaky; per-config calls would multiply embed calls ~8x)."""
    by_name = {c["name"]: c for c in configs}
    rows = {name: {"config": name, "queries": len(queries),
                   "_parts": [], "_errs": []} for name in by_name}
    chunks = [queries[i:i + chunk] for i in range(0, len(queries), chunk)]
    for attempt in range(embed_retries + 1):
        if attempt:
            time.sleep(20 * attempt)
            for r in rows.values():
                r["_parts"], r["_errs"] = [], []
        abort = False
        for ci, ch in enumerate(chunks):
            payload = {"collection": coll, "k": k, "configs": configs,
                       "queries": ch, "details": True}
            res = req("POST", base, "/eval", payload)
            if res.get("error"):
                print(f"  {coll} chunk{ci}: transport error {res['error']}",
                      file=sys.stderr)
                abort = True
                break
            results = res.get("results") or []
            if len(results) != len(configs):
                print(f"  {coll} chunk{ci}: got {len(results)} results for "
                      f"{len(configs)} configs", file=sys.stderr)
            for r in results:
                name = r.get("config") or "?"
                if name in rows:
                    rows[name]["_parts"].append((res.get("queries", len(ch)), r))
            # embed-flaky detection: every result errored on embed
            errs = [str(r.get("error", "")) for r in results]
            if results and all(any(s in e.lower() for s in EMBED_ERR)
                               for e in errs if e):
                print(f"  {coll} chunk{ci}: all configs embed-failed, "
                      f"retry {attempt+1}", flush=True)
                abort = True
                break
        if not abort:
            break
    out = []
    for name, row in rows.items():
        parts = row["_parts"]
        if not parts:
            out.append({"config": name, "queries": len(queries),
                        "error": "no results (transport/embed retries exhausted)"})
            continue
        total_q = sum(q for q, _ in parts)
        m = {"config": name, "queries": total_q}
        for f in ("recallAtK", "ndcgAtK", "mrr", "p50Ms", "p95Ms", "p99Ms"):
            num = sum(((r.get(f) or 0) * q) for q, r in parts)
            m[f] = round(num / total_q, 4) if total_q else 0
        err = next((r.get("error") for _, r in parts if r.get("error")), None)
        if err:
            m["error"] = err
        pq = []
        for _, r in parts:
            pq.extend(r.get("perQuery") or [])
        if pq:
            m["perQuery"] = pq
        out.append(m)
        print(f"  {coll} {name:22s} r@{k}={m.get('recallAtK')} "
              f"ndcg={m.get('ndcgAtK')} mrr={m.get('mrr')} "
              f"p50={m.get('p50Ms')}ms" + (f" ERR={err}" if err else ""),
              flush=True)
    return {"collection": coll, "k": k, "queries": len(queries), "results": out}


def drift_pass(base, coll, queries, k, algos, outdir):
    """Per-query top-k keys+scores per algorithm; Jaccard + score deltas vs flat."""
    results = {}
    for q in queries:
        qid = q.get("id", q["query"][:40])
        per_algo = {}
        for algo in algos:
            payload = {"collection": coll, "query": q["query"], "k": k,
                       "algorithm": algo}
            res = req("POST", base, "/vector-search", payload, timeout=300)
            hits = res.get("results", []) if isinstance(res, dict) else []
            per_algo[algo] = [
                {"key": (h.get("document") or {}).get("key"),
                 "score": h.get("score")} for h in hits]
            time.sleep(0.3)
        results[qid] = {"query": q["query"], "algos": per_algo}
        flat_keys = {h["key"] for h in per_algo.get("flat", []) if h["key"]}
        line = [f"{qid}:"]
        for algo in algos:
            if algo == "flat":
                continue
            keys = {h["key"] for h in per_algo.get(algo, []) if h["key"]}
            inter = len(flat_keys & keys)
            union = len(flat_keys | keys) or 1
            jac = round(inter / union, 3)
            # mean abs score delta on shared keys
            fs = {h["key"]: h["score"] for h in per_algo.get("flat", [])}
            deltas = [abs(h["score"] - fs[h["key"]]) for h in per_algo.get(algo, [])
                      if h["key"] in fs and h["score"] is not None
                      and fs[h["key"]] is not None]
            md = round(sum(deltas) / len(deltas), 4) if deltas else None
            line.append(f"{algo}: jac={jac} n={len(keys)} dScore={md}")
        print("  " + " | ".join(line), flush=True)
    (Path(outdir) / f"drift-{coll}.json").write_text(json.dumps(results, indent=1))
    return results


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://100.72.146.39:11123/v1")
    ap.add_argument("--golden", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--k", type=int, default=10)
    ap.add_argument("--chunk", type=int, default=3)
    ap.add_argument("--drift", action="store_true")
    ap.add_argument("--drift-algs", default="flat,sq,sq4,pq,opq,bq")
    ap.add_argument("--reps", type=int, default=1,
                    help="repeat eval passes (seed check)")
    args = ap.parse_args()

    golden = json.loads(Path(args.golden).read_text())
    outdir = Path(args.out)
    outdir.mkdir(parents=True, exist_ok=True)

    vector_configs = []
    for a in args.drift_algs.split(","):
        if a == "flat":
            vector_configs.append({"name": "vector/flat", "searchType": "vector",
                                   "vectorAlgorithm": "flat"})
        elif a != "quantized":
            vector_configs.append({"name": f"vector/{a}", "searchType": "vector",
                                   "vectorAlgorithm": a})
    configs = vector_configs + [
        {"name": "fts/bm25", "searchType": "fts", "algorithm": "bm25"},
        {"name": "hybrid", "searchType": "hybrid"},
    ]

    all_rows = []
    for rep in range(args.reps):
        for coll, queries in golden.items():
            print(f"== rep{rep} {coll} ({len(queries)} queries)", flush=True)
            t0 = time.monotonic()
            res = eval_collection(args.base, coll, queries, args.k, configs,
                                  args.chunk)
            res["rep"] = rep
            res["seconds"] = round(time.monotonic() - t0, 1)
            all_rows.append(res)
            tag = f"r{rep}-" if args.reps > 1 else ""
            (outdir / f"eval-{tag}{coll}.json").write_text(json.dumps(res, indent=1))
        (outdir / f"eval-summary{'-r'+str(rep) if args.reps>1 else ''}.json")\
            .write_text(json.dumps(all_rows, indent=1))

    if args.drift:
        algos = args.drift_algs.split(",")
        for coll, queries in golden.items():
            print(f"== drift {coll}", flush=True)
            drift_pass(args.base, coll, queries, args.k, algos, outdir)


if __name__ == "__main__":
    main()
