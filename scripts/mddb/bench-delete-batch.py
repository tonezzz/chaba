#!/usr/bin/env python3
"""Bench /v1/delete-batch on a live mddb bank (card mddb-fork-...-904ac2, MEM-3288).

Adds N probe docs to a scratch collection, times add-batch and delete-batch,
verifies the collection is empty afterwards, then deletes the collection.
Safe to re-run: pre-cleans the collection first.

Usage (run where the bank is reachable — e.g. on idc03 for mddb-ops):
    python3 scripts/mddb/bench-delete-batch.py \
        --base http://100.102.134.91:11026/v1 \
        --collection bench-deletebatch-verify --docs 500 --runs 2

NOTE: mddb-ops sets MDDB_HTTP_WRITE_TIMEOUT=900s — add-batch on a large
bank under write load can take minutes server-side while still committing;
the client timeout below matches the server ceiling.
"""
import argparse
import json
import sys
import time
import urllib.error
import urllib.request


def post(base, path, payload, timeout):
    req = urllib.request.Request(
        base.rstrip("/") + path, data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"})
    t0 = time.monotonic()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return time.monotonic() - t0, r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return time.monotonic() - t0, e.code, e.read().decode()[:500]


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--base", default="http://100.102.134.91:11026/v1",
                    help="mddb HTTP base incl. /v1 (default: idc03 mddb-ops)")
    ap.add_argument("--collection", default="bench-deletebatch-verify")
    ap.add_argument("--docs", type=int, default=500)
    ap.add_argument("--runs", type=int, default=2,
                    help="delete-batch repetitions (run 2+ hits notFound path)")
    ap.add_argument("--timeout", type=int, default=900)
    args = ap.parse_args()

    base, coll, n = args.base, args.collection, args.docs
    keys = [{"key": f"bench-{i:05d}", "lang": "en"} for i in range(n)]

    try:
        with urllib.request.urlopen(base.rstrip("/") + "/health",
                                    timeout=10) as resp:
            print("health:", json.loads(resp.read()).get("status"))
    except Exception as e:
        print("health check failed:", e)
        return 1

    # pre-clean residue from any earlier run
    t, st, r = post(base, "/delete-batch",
                    {"collection": coll, "documents": keys}, args.timeout)
    print(f"pre-clean delete-batch x{n}: {t:.2f}s http={st} -> {str(r)[:200]}")

    payload = [{"key": f"bench-{i:05d}", "lang": "en",
                "contentMd": f"delete-batch bench probe {i} " + "x" * 180,
                "meta": {"probe": ["deletebatch-bench"]}} for i in range(n)]
    t, st, r = post(base, "/add-batch",
                    {"collection": coll, "documents": payload,
                     "options": {"skipEmbeddings": True}}, args.timeout)
    print(f"add-batch x{n}: {t:.2f}s http={st} -> {str(r)[:300]}")
    if st != 200:
        return 1

    for run in range(1, args.runs + 1):
        t, st, r = post(base, "/delete-batch",
                        {"collection": coll, "documents": keys}, args.timeout)
        if isinstance(r, dict):
            d = r.get("deleted", 0)
            nf = r.get("notFound", r.get("not_found", 0))
            fl = r.get("failed", 0)
            print(f"delete-batch x{n} run{run}: {t:.2f}s "
                  f"({n / t:.0f} docs/s) deleted={d} notFound={nf} "
                  f"failed={fl} http={st}")
        else:
            print(f"delete-batch x{n} run{run}: {t:.2f}s http={st} -> {str(r)[:300]}")

    t, st, r = post(base, "/search",
                    {"collection": coll, "query": "", "limit": 10,
                     "sort": "key", "asc": True}, 60)
    hits = len(r) if isinstance(r, list) else len(
        r.get("results") or r.get("documents") or [])
    print(f"post-check search hits: {hits} ({t:.2f}s)")

    t, st, r = post(base, "/delete-collection",
                    {"collection": coll}, args.timeout)
    print(f"delete-collection: {t:.2f}s http={st} -> {str(r)[:200]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
