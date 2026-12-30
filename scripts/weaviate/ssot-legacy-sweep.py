#!/usr/bin/env python3
"""Sweep legacy auto-UUID objects out of Weaviate SSOTDocument.

The pre-KNB-3664 indexer let Weaviate assign random UUIDs; the incremental
indexer uses deterministic UUIDs = uuid5-style sha256("SSOTDocument|<path>|<chunkIndex>").
An object is legacy iff its stored id != chunkUuid(path, chunkIndex).
Safe to run any time: deterministic objects always match, legacy never do.

Usage: ssot-legacy-sweep.py [--dry-run] [--delete]
"""
import hashlib, json, sys, time, urllib.request
from concurrent.futures import ThreadPoolExecutor

WV = "http://100.123.163.11:8084"
CLS = "SSOTDocument"
DRY = "--delete" not in sys.argv  # dry-run unless --delete passed


def chunk_uuid(path, idx):
    h = hashlib.sha256(f"{CLS}|{path}|{idx}".encode()).hexdigest()[:32]
    return f"{h[0:8]}-{h[8:12]}-{h[12:16]}-{h[16:20]}-{h[20:32]}"


def api(path, method="GET", payload=None, timeout=60):
    req = urllib.request.Request(
        WV + path,
        data=json.dumps(payload).encode() if payload is not None else None,
        headers={"Content-Type": "application/json"},
        method=method,
    )
    with urllib.request.urlopen(req, timeout=timeout) as r:
        body = r.read()
        return json.loads(body) if body else {}


def fetch_all():
    """Paginate /v1/objects by `after` cursor; yield (id, path, chunkIndex)."""
    after = "00000000-0000-0000-0000-000000000000"
    n = 0
    while True:
        d = api(f"/v1/objects?class={CLS}&limit=1000&after={after}")
        objs = d.get("objects") or []
        if not objs:
            break
        for o in objs:
            p = o.get("properties") or {}
            yield o["id"], p.get("path"), p.get("chunkIndex")
        after = objs[-1]["id"]
        n += len(objs)
        print(f"  scanned {n}", file=sys.stderr, flush=True)
        if len(objs) < 1000:
            break


def main():
    total = legacy = 0
    bad = []
    for oid, path, idx in fetch_all():
        total += 1
        expected = chunk_uuid(path, idx) if (path and isinstance(idx, int)) else None
        if oid != expected:
            legacy += 1
            bad.append(oid)
    print(f"total={total} legacy={legacy} deterministic={total-legacy}")
    with open("/tmp/ssotdoc-legacy-uuids.json", "w") as f:
        json.dump(bad, f)
    print("wrote /tmp/ssotdoc-legacy-uuids.json")
    if DRY or not bad:
        return
    t0 = time.time()
    done = [0]

    def dele(oid):
        try:
            api(f"/v1/objects/{CLS}/{oid}", method="DELETE", timeout=30)
            done[0] += 1
        except Exception as e:
            print(f"delete fail {oid}: {e}", file=sys.stderr)

    with ThreadPoolExecutor(max_workers=8) as ex:
        list(ex.map(dele, bad))
    print(f"deleted {done[0]}/{len(bad)} in {time.time()-t0:.0f}s")


if __name__ == "__main__":
    main()
