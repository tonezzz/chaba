#!/usr/bin/env python3
"""Fetch dense top-50 pools for `new: true` queries via the live mddb
bank, same method as scripts/ada/bge-hybrid-judged.py phase 1:
per-collection /v1/vector-search topK=50, merge by raw score, keep only
doc ids present in the docs.jsonl eval snapshot.

Run from this directory with docs.jsonl + queries50.jsonl present:
  python3 fetch_pools.py
Writes pools-new.json {qid: {dense: [docid,...], ...}}.
"""
import concurrent.futures
import importlib.util
import json
import sys
import time
from pathlib import Path

WORK = Path(__file__).resolve().parent
REPO = WORK.parent.parent  # evals/<name> -> repo root
BASE = "http://100.123.163.11:11028/v1"
ADAPTER = REPO / "scripts/ada/bge-hybrid-recall.py"

spec = importlib.util.spec_from_file_location("bge_hybrid", ADAPTER)
hy = importlib.util.module_from_spec(spec)
spec.loader.exec_module(hy)

queries = [json.loads(l) for l in open(WORK / "queries50.jsonl")
           if l.strip()]
new_qs = [q for q in queries if q.get("new")]
docs = [json.loads(l) for l in open(WORK / "docs.jsonl") if l.strip()]
eval_ids = {d["id"] for d in docs if d.get("status") != "retracted"}
colls = sorted({d["collection"] for d in docs})
print(f"{len(new_qs)} new queries, {len(eval_ids)} eval docs, "
      f"{len(colls)} collections", flush=True)

out = {}
for n, q in enumerate(new_qs, 1):
    t0 = time.monotonic()
    dense_hits = []
    errs = 0
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        futs = [pool.submit(hy.vector_collection, BASE, c, q["query"], 50)
                for c in colls]
        for f in concurrent.futures.as_completed(futs):
            try:
                _c, hits, _e = f.result()
                dense_hits.extend(hits)
            except Exception as e:
                errs += 1
                print(f"  coll err: {e}", file=sys.stderr)
    best = {}
    for doc_id, _rank, score in dense_hits:
        if doc_id in eval_ids:
            best[doc_id] = max(score or 0, best.get(doc_id, 0))
    dense = [i for i, _s in sorted(best.items(), key=lambda t: -t[1])][:50]
    out[q["qid"]] = {"query": q["query"], "dense": dense,
                     "n_raw": len(dense_hits), "errors": errs,
                     "latency_s": round(time.monotonic() - t0, 2)}
    print(f"{n}/{len(new_qs)} {q['qid']} pool={len(dense)} "
          f"raw={len(dense_hits)} errs={errs} "
          f"{out[q['qid']]['latency_s']}s", flush=True)
    json.dump(out, open(WORK / "pools-new.json", "w"), ensure_ascii=False)
print("done")
