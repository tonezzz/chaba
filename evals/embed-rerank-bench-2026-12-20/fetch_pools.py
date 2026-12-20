#!/usr/bin/env python3
"""fetch_pools.py — rebuild dense candidate pools for the rerank bench.

Card prod-rerank-adoption-decision. The /tmp/embedeval fixture is gone;
this rebuilds the dense half against the LIVE prod bank (idc03 :11023,
provider=bge-m3 — same space the eval snapshot was built in).

Per query: /v1/vector-search topK=50 on every collection present in
docs.jsonl, merged by raw score (best score per doc), filtered to
snapshot doc ids, truncated to 50. Writes pools-dense.json
{qid: {"dense": [[docid, score], ...]}} incrementally (resumable).

Run on idc03 from the fixture dir (~/data/embedeval-rerank):
  python3 fetch_pools.py [--base http://100.102.134.91:11023/v1]
"""
import argparse
import concurrent.futures
import json
import sys
import time
import urllib.request
from pathlib import Path

WORK = Path(__file__).resolve().parent


def request_json(url, payload, timeout=60, attempts=3):
    req = urllib.request.Request(
        url, data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"})
    err = None
    for attempt in range(attempts):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return json.loads(r.read())
        except Exception as e:
            err = e
            if attempt + 1 < attempts:
                time.sleep(1.5 * (attempt + 1))
    raise err


def vector_collection(base, collection, query, limit):
    payload = request_json(
        f"{base}/vector-search",
        {"collection": collection, "query": query, "topK": limit,
         "includeContent": False},
        timeout=45)
    hits = []
    for hit in payload.get("results") or []:
        doc = hit.get("document") or {}
        if doc.get("id"):
            hits.append((doc["id"], hit.get("score")))
    return hits


def base_for(collection, primary, cms):
    """Route collections to the mddb instance that hosts them.

    :11023 (mddb primary) holds the ada-ha-bank-* memory banks;
    :11027 (mddb-cms) holds ada-cms-pages, infrastructure-ssot,
    documents, kb-*, chaba-* — verified via /v1/vector-stats
    2026-12-20."""
    return cms if collection.startswith(
        ("ada-cms", "infrastructure-ssot", "documents", "kb-",
         "chaba-")) else primary


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://100.102.134.91:11023/v1")
    ap.add_argument("--cms-base",
                    default="http://100.102.134.91:11027/v1")
    ap.add_argument("--k", type=int, default=50)
    a = ap.parse_args()

    queries = [json.loads(l) for l in open(WORK / "queries.jsonl")
               if l.strip()]
    docs = [json.loads(l) for l in open(WORK / "docs.jsonl")
            if l.strip()]
    eval_ids = {d["id"] for d in docs if d.get("status") != "retracted"}
    colls = sorted({d["collection"] for d in docs})
    print(f"{len(queries)} queries, {len(eval_ids)} eval docs, "
          f"{len(colls)} collections", flush=True)

    out_path = WORK / "pools-dense.json"
    out = json.load(open(out_path)) if out_path.exists() else {}
    errors = 0
    for n, q in enumerate(queries, 1):
        qid = q["qid"]
        if qid in out:
            continue
        t0 = time.monotonic()
        best = {}
        n_raw = 0
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            futs = [pool.submit(
                vector_collection,
                base_for(c, a.base, a.cms_base), c, q["query"], a.k)
                for c in colls]
            for f in concurrent.futures.as_completed(futs):
                try:
                    for doc_id, score in f.result():
                        n_raw += 1
                        if doc_id in eval_ids:
                            best[doc_id] = max(score or 0,
                                               best.get(doc_id, 0))
                except Exception as e:
                    errors += 1
                    print(f"  coll err: {e}", file=sys.stderr)
        dense = sorted(best.items(), key=lambda t: -t[1])[:a.k]
        out[qid] = {"dense": [[i, round(s, 6)] for i, s in dense],
                    "n_raw": n_raw, "errors": errors,
                    "latency_s": round(time.monotonic() - t0, 2)}
        print(f"{n}/{len(queries)} {qid} pool={len(dense)} "
              f"raw={n_raw} {out[qid]['latency_s']}s", flush=True)
        json.dump(out, open(out_path, "w"), ensure_ascii=False)
    print(f"done errors={errors}")


if __name__ == "__main__":
    main()
