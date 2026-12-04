#!/usr/bin/env python3
"""host-logs-drain.py — bulk-expiry drain for the mddb-ops host-logs
collection when deleteWhere is too slow to matter (~55 docs/min at
400k+ expired docs, card mddb-ops-host-logs-400k-expired-docs-del-e01433).

Two phases:

  keys    Stream an /v1/export NDJSON dump and emit {"key","lang"} for
          every doc whose meta.ts is older than --days. Exact keys —
          immune to the meta-filter eval cost and to key-scheme quirks
          (hostlog/<host>/<rt_us[-12:]>-<hash8> wraps ~11.6d, so a
          key-range delete cannot separate expired from live docs).

  delete  POST /v1/delete-batch chunks of --chunk keys to --dst.
          Idempotent: notFound docs are counted and skipped, so the
          phase is safe to re-run and safe against docs that expired
          between enumeration and drain.

Usage:
  host-logs-drain.py keys --ndjson host-logs.ndjson --days 3 \
      --out expired-keys.jsonl [--collection host-logs] [--ts-key ts]
  host-logs-drain.py delete --keys expired-keys.jsonl \
      --dst http://100.102.134.91:11026/v1 [--chunk 1000] [--delay 0]

--delay sleeps N seconds between chunks — keeps delete-batch txs from
monopolizing the single bbolt write lock so live /v1/add writes keep
getting slots (write-latency stability while draining, MEM-1701).
"""

import argparse
import json
import sys
import time
import urllib.request


def cmd_keys(a) -> int:
    from datetime import datetime, timedelta, timezone
    cutoff = (datetime.now(timezone.utc) - timedelta(days=a.days)) 
    cutoff = cutoff.isoformat()
    n_in = n_exp = n_bad = 0
    t0 = time.monotonic()
    with open(a.ndjson, "r", encoding="utf-8", errors="replace") as fin, \
            open(a.out, "w", encoding="utf-8") as fout:
        for line in fin:
            line = line.strip()
            if not line:
                continue
            n_in += 1
            try:
                d = json.loads(line)
            except json.JSONDecodeError:
                n_bad += 1
                continue
            ts = ((d.get("meta") or {}).get(a.ts_key) or [""])[0]
            if ts and ts < cutoff:
                fout.write(json.dumps({"key": d["key"],
                                       "lang": d.get("lang", "en")})
                           + "\n")
                n_exp += 1
            if n_in % 100000 == 0:
                print(f"... {n_in} docs, {n_exp} expired, "
                      f"{time.monotonic() - t0:.0f}s", file=sys.stderr)
    print(f"keys: {n_in} docs scanned ({n_bad} unparseable), "
          f"{n_exp} expired -> {a.out} "
          f"(cutoff {cutoff}, >={a.days}d on {a.ts_key}) "
          f"in {time.monotonic() - t0:.0f}s")
    return 0


def _post(base: str, path: str, body: dict, timeout: int = 300):
    req = urllib.request.Request(
        f"{base}{path}", data=json.dumps(body).encode(),
        headers={"content-type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


def cmd_delete(a) -> int:
    keys = []
    with open(a.keys, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                keys.append(json.loads(line))
    total = len(keys)
    print(f"delete: {total} keys -> {a.dst} "
          f"(chunk={a.chunk}, collection={a.collection})")
    deleted = notfound = failed = calls = 0
    t0 = time.monotonic()
    i = 0
    while i < total:
        chunk = keys[i:i + a.chunk]
        body = {"collection": a.collection, "documents": chunk}
        for attempt in range(4):
            try:
                r = _post(a.dst, "/delete-batch", body)
                break
            except Exception as e:
                if attempt == 3:
                    print(f"chunk @{i}: FAILED after retries — {e}",
                          file=sys.stderr)
                    r = None
                else:
                    time.sleep(5 * (attempt + 1))
        calls += 1
        if r is not None:
            deleted += r.get("deleted", 0)
            notfound += r.get("notFound", r.get("not_found", 0))
            failed += r.get("failed", 0)
            errs = r.get("errors") or []
            if errs:
                failed += len(errs) - (r.get("failed") or 0)
        i += a.chunk
        if a.delay:
            time.sleep(a.delay)
        if calls % 20 == 0 or i >= total:
            rate = deleted / max(time.monotonic() - t0, 0.001)
            print(f"  {i}/{total} sent, deleted={deleted} "
                  f"notFound={notfound} failed={failed} "
                  f"({rate:.0f}/s, {calls} calls, "
                  f"{time.monotonic() - t0:.0f}s)", flush=True)
    print(f"delete: done — sent {total}, deleted {deleted}, "
          f"notFound {notfound}, failed {failed}, {calls} calls "
          f"in {time.monotonic() - t0:.0f}s")
    return 0 if failed == 0 else 1


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=
                                argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)

    k = sub.add_parser("keys", help="NDJSON export -> expired keys JSONL")
    k.add_argument("--ndjson", required=True)
    k.add_argument("--out", required=True)
    k.add_argument("--days", type=float, default=3.0)
    k.add_argument("--ts-key", default="ts")
    k.add_argument("--collection", default="host-logs")
    k.set_defaults(fn=cmd_keys)

    d = sub.add_parser("delete", help="delete-batch drain of keys JSONL")
    d.add_argument("--keys", required=True)
    d.add_argument("--dst", required=True,
                   help="mddb base URL, e.g. http://host:11026/v1")
    d.add_argument("--collection", default="host-logs")
    d.add_argument("--chunk", type=int, default=1000)
    d.add_argument("--delay", type=float, default=0.0,
                   help="seconds to sleep between chunks")
    d.set_defaults(fn=cmd_delete)

    a = p.parse_args()
    return a.fn(a)


if __name__ == "__main__":
    sys.exit(main())
