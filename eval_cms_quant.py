#!/usr/bin/env python3
"""CMS-plane (:11027) QUANT-TIER A/B: flat vs quantized(int8) vs fts vs hybrid.

Converts scripts/mddb/spike-cms-bge/golden_set.json qrels into mddb
/v1/eval inline `queries` and runs them per collection, chunked like
tests/bench/run_collection_evals.py (30s write timeout).

Usage: python3 eval_cms_quant.py [--out DIR]
"""
import argparse
import json
import sys
import time
import urllib.request
import urllib.error
from pathlib import Path

REPO = Path(__file__).resolve().parent
GOLDEN = REPO / "scripts/mddb/spike-cms-bge/golden_set.json"
MDDB_CMS = "http://idc03.taila0626a.ts.net:11027/v1"

CONFIGS = [
    {"name": "vector/flat", "searchType": "vector", "vectorAlgorithm": "flat"},
    {"name": "vector/quantized(int8)", "searchType": "vector", "vectorAlgorithm": "quantized"},
    {"name": "fts/bm25", "searchType": "fts", "algorithm": "bm25"},
    {"name": "hybrid", "searchType": "hybrid"},
]


def req(method, path, payload=None, timeout=300):
    data = json.dumps(payload).encode() if payload is not None else None
    r = urllib.request.Request(f"{MDDB_CMS}{path}", data=data, method=method,
                               headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(r, timeout=timeout) as resp:
            return json.loads(resp.read())
    except urllib.error.HTTPError as e:
        print(f"  HTTP {e.code}: {e.read()[:300]}", file=sys.stderr)
        return None
    except Exception as e:
        print(f"  ERR: {e}", file=sys.stderr)
        return None


def merge(parts):
    total_q = sum(p.get("queries", 0) for p in parts)
    row = {"queries": total_q}
    for f in ("recallAtK", "ndcgAtK", "mrr", "p50Ms", "p95Ms", "p99Ms"):
        num = sum((p["results"][0].get(f) or 0) * p.get("queries", 0)
                  for p in parts if p.get("results"))
        row[f] = round(num / total_q, 4) if total_q else 0
    row["config"] = parts[0]["results"][0].get("config", "") if parts else ""
    row["error"] = next((p["results"][0].get("error") for p in parts
                         if p.get("results") and p["results"][0].get("error")), None)
    return row


def eval_collection(coll, queries, k, chunk):
    chunks = [queries[i:i + chunk] for i in range(0, len(queries), chunk)]
    rows = []
    for cfg in CONFIGS:
        parts = []
        for ch in chunks:
            payload = {"collection": coll, "k": k, "configs": [cfg],
                       "queries": ch}
            res = req("POST", "/eval", payload)
            if res is None:
                return None
            parts.append(res)
        sub = []
        for p in parts:
            if p.get("results"):
                q2 = dict(p)
                q2["results"] = [p["results"][0]]
                sub.append(q2)
        if sub:
            rows.append(merge(sub))
    return {"collection": coll, "k": k, "queries": len(queries),
            "results": rows}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--k", type=int, default=10)
    ap.add_argument("--chunk", type=int, default=3)
    ap.add_argument("--out", default="eval-results")
    args = ap.parse_args()

    golden = json.loads(GOLDEN.read_text())["queries"]
    by_coll = {}
    for i, q in enumerate(golden):
        by_coll.setdefault(q["collection"], []).append(
            {"id": f"g{i}", "query": q["query"],
             "expectedKeys": q["relevant"]})

    outdir = Path(args.out) / time.strftime("%Y-%m-%d")
    outdir.mkdir(parents=True, exist_ok=True)
    all_rows = []
    for coll in sorted(by_coll):
        qs = by_coll[coll]
        print(f"== {coll} ({len(qs)} queries)", flush=True)
        t0 = time.monotonic()
        res = eval_collection(coll, qs, args.k, args.chunk)
        if res is None:
            print("   FAILED", flush=True)
            continue
        res["seconds"] = round(time.monotonic() - t0, 1)
        all_rows.append(res)
        for r in res["results"]:
            print(f"   {r['config']:24s} r@{args.k}={r['recallAtK']} "
                  f"ndcg={r['ndcgAtK']} mrr={r['mrr']} p50={r['p50Ms']}ms"
                  + (f" ERR={r['error']}" if r.get("error") else ""),
                  flush=True)
        (outdir / f"eval-cms-{coll}.json").write_text(json.dumps(res, indent=2))
    (outdir / "eval-cms-summary.json").write_text(json.dumps(all_rows, indent=2))
    print(f"wrote {outdir}")


if __name__ == "__main__":
    main()
