#!/usr/bin/env python3
"""Targeted doc-level re-embed for collections holding minority legacy-dim
vectors (e.g. 768-dim chunks in an otherwise 1024-dim bge-m3 bank).

Collection-wide `POST /v1/vector-reindex {force:true}` re-embeds EVERY chunk
(ada-ha-bank-devin-tony = ~114k chunks, 20-45h, and in-memory jobs die on
mddb restart). When only a few hundred docs still carry the old dim, the
surgical path is: flat queryVector@768 (topK=1000, threshold=-1.0) -> unique
doc keys -> GET /v1/get -> POST /v1/delete -> POST /v1/add (same
contentMd/meta/lang). /v1/add on an existing doc skips re-embedding on
content-hash match, so delete-first is required (lesson from
dispatch 25691231-212556).

Usage:
    python3 scripts/mddb/reembed-legacy-dim-docs.py \
        --collection ada-ha-bank-devin-tony --dim 768 --dry-run
    python3 scripts/mddb/reembed-legacy-dim-docs.py \
        --collection ada-ha-bank-devin-tony --dim 768 --workers 6

Env:
    MDDB_BASE   default http://100.102.134.91:11023
    EMBED_URL   default http://100.102.134.91:11436
    MDDB_MODEL  default bge-m3
"""
import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor

MDDB = os.environ.get("MDDB_BASE", "http://100.102.134.91:11023").rstrip("/")
EMBED = os.environ.get("EMBED_URL", "http://100.102.134.91:11436").rstrip("/")
MODEL = os.environ.get("MDDB_MODEL", "bge-m3")


def post(url: str, payload: dict, timeout: int = 60, attempts: int = 3) -> dict:
    req = urllib.request.Request(
        url, data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"}, method="POST")
    err = None
    for i in range(attempts):
        try:
            return json.loads(urllib.request.urlopen(req, timeout=timeout).read())
        except Exception as exc:  # noqa: BLE001 - retry any transport/HTTP error
            err = exc
            if i + 1 < attempts:
                time.sleep(2 * (i + 1))
    raise err


def get_probe_vector(dim: int) -> list[float]:
    d = post(f"{EMBED}/api/embed", {"model": MODEL, "input": "dim probe"},
             timeout=60)
    emb = (d.get("embeddings") or [[]])[0]
    if len(emb) < dim:
        raise RuntimeError(f"embed dim {len(emb)} < requested {dim}")
    return emb[:dim]


def legacy_keys(collection: str, vec: list[float], top_k: int) -> list[str]:
    d = post(f"{MDDB}/v1/vector-search", {
        "collection": collection, "queryVector": vec, "topK": top_k,
        "algorithm": "flat", "threshold": -1.0}, timeout=120)
    keys = sorted({(r.get("document") or {}).get("key")
                   for r in (d.get("results") or [])} - {None})
    total = d.get("total")
    if total is not None and total > top_k:
        print(f"WARNING: total={total} > topK={top_k} — result truncated, "
              f"raise --top-k", file=sys.stderr)
    return keys


def queue_depth() -> "tuple[int, int]":
    """(depth, statsAgeSeconds). vector-stats is computed every ~5min and can
    lag reality by minutes — a stale snapshot must not gate launches."""
    try:
        d = post(f"{MDDB}/v1/vector-stats", {}, timeout=15)
        q = d.get("queue") or {}
        return int(q.get("depth", -1)), int(d.get("statsAgeSeconds") or 0)
    except Exception:  # noqa: BLE001
        return -1, 0


def wait_queue_room(max_depth: int, deadline_s: float = 300) -> bool:
    """Hold before /v1/add while the embed queue is deep — the queue has a
    hard cap (size=1000 on :11023) and overflow DROPS embeds, which would
    leave re-added docs with no vectors at all. Stats older than ~4min are
    treated as unknown and do not gate (they'd park workers on a stale
    snapshot while the real queue drains)."""
    if max_depth <= 0:
        return True
    t0 = time.time()
    while time.time() - t0 < deadline_s:
        d, age = queue_depth()
        if d < 0 or age > 240 or d < max_depth:
            return True
        time.sleep(5)
    return False


def reembed_one(collection: str, key: str, dry_run: bool,
                queue_max: int, rescue_path: str) -> str:
    try:
        doc = post(f"{MDDB}/v1/get",
                   {"collection": collection, "key": key, "lang": "en"},
                   timeout=30)
    except Exception as exc:  # noqa: BLE001
        return f"GET-FAIL {key}: {exc}"
    lang = doc.get("lang") or "en"
    content = doc.get("contentMd") or ""
    meta = doc.get("meta") or {}
    if dry_run:
        return f"ok {key} content={len(content)}B"
    # Wait for embed-queue room BEFORE mutating: the queue has a hard cap
    # (size=1000 on :11023) and overflow DROPS embeds. QUEUE-BUSY here means
    # nothing was deleted — safe for the caller to retry the key later.
    if not wait_queue_room(queue_max):
        return f"QUEUE-BUSY {key}"
    try:
        post(f"{MDDB}/v1/delete",
             {"collection": collection, "key": key, "lang": lang}, timeout=30)
    except urllib.error.HTTPError as exc:
        if exc.code != 404:
            return f"DEL-FAIL {key}: HTTP {exc.code}"
    except Exception as exc:  # noqa: BLE001
        return f"DEL-FAIL {key}: {exc}"
    try:
        post(f"{MDDB}/v1/add", {
            "collection": collection, "key": key, "lang": lang,
            "contentMd": content, "meta": meta}, timeout=120)
    except Exception as exc:  # noqa: BLE001
        # Doc is deleted — rescue the payload so content is never lost,
        # then report for manual/retry recovery.
        with open(rescue_path, "a") as fh:
            fh.write(json.dumps({"collection": collection, "key": key,
                                 "lang": lang, "contentMd": content,
                                 "meta": meta, "error": str(exc)}) + "\n")
        return f"ADD-FAIL-RESCUED {key}: {exc}"
    return f"ok {key}"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--collection", required=True)
    ap.add_argument("--dim", type=int, default=768,
                    help="legacy dim to hunt (default 768; vector = first N dims)")
    ap.add_argument("--top-k", type=int, default=1000)
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--limit", type=int, default=0, help="cap docs processed")
    ap.add_argument("--queue-max", type=int, default=400,
                    help="hold /v1/add while embed queue depth >= this "
                         "(0 disables; queue cap is 1000, overflow drops)")
    ap.add_argument("--rescue", default="/tmp/mddb-reembed-rescue.jsonl",
                    help="append deleted-but-unadded doc payloads here")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    vec = get_probe_vector(args.dim)
    keys = legacy_keys(args.collection, vec, args.top_k)
    if args.limit:
        keys = keys[: args.limit]
    print(f"{args.collection}: {len(keys)} docs carry @{args.dim} vectors")
    if not keys:
        return 0

    ok = fail = 0
    retry_keys = []
    t0 = time.time()
    with ThreadPoolExecutor(max_workers=args.workers) as ex:
        for i, res in enumerate(ex.map(
                lambda k: reembed_one(args.collection, k, args.dry_run,
                                      args.queue_max, args.rescue), keys), 1):
            if res.startswith("ok"):
                ok += 1
            elif res.startswith("QUEUE-BUSY"):
                retry_keys.append(res.split(None, 1)[1])
            else:
                fail += 1
                print("  " + res, file=sys.stderr)
            if i % 50 == 0 or i == len(keys):
                rate = i / max(1e-9, time.time() - t0)
                print(f"  {i}/{len(keys)} ok={ok} fail={fail} "
                      f"queue-retry={len(retry_keys)} ({rate:.1f}/s)", flush=True)
    # QUEUE-BUSY keys were never mutated — one retry pass after the queue
    # has had time to drain.
    for attempt in range(3):
        if not retry_keys:
            break
        print(f"retry pass {attempt + 1}: {len(retry_keys)} queue-busy keys",
              flush=True)
        time.sleep(30)
        still = []
        with ThreadPoolExecutor(max_workers=args.workers) as ex:
            for res in ex.map(
                    lambda k: reembed_one(args.collection, k, args.dry_run,
                                          args.queue_max, args.rescue),
                    retry_keys):
                if res.startswith("ok"):
                    ok += 1
                elif res.startswith("QUEUE-BUSY"):
                    still.append(res.split(None, 1)[1])
                else:
                    fail += 1
                    print("  " + res, file=sys.stderr)
        retry_keys = still
    if retry_keys:
        print(f"gave up on {len(retry_keys)} queue-busy keys: "
              f"{retry_keys[:10]}", file=sys.stderr)
        fail += len(retry_keys)
    print(f"done: ok={ok} fail={fail} in {time.time()-t0:.0f}s")
    return 1 if fail else 0


if __name__ == "__main__":
    raise SystemExit(main())
