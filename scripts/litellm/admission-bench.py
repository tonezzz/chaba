#!/usr/bin/env python3
"""admission-bench — bench/verify driver for llm-admission-shim.

Per listener: dumps /health gate state, then times N requests and
reports status histogram + latency percentiles. Used for the
idle->pass / loaded->503 / recovered->pass cycle and the added-latency
measurement (compare --url against the same path on the raw upstream).

Usage:
  admission-bench.py --url http://127.0.0.1:11470 --path /api/version -n 30
  admission-bench.py --health http://127.0.0.1:11470/health
  admission-bench.py --deny-check --url http://127.0.0.1:11471 --path /api/version
      # asserts every response is 503 with an admission_denied body and
      # reports the max observed latency (the fail-fast budget check)

Output: one JSON object on stdout.
"""
import argparse
import json
import sys
import time
import urllib.request
import urllib.error


def _req(url, timeout=30):
    t0 = time.time()
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            body = r.read()
            return r.status, body, (time.time() - t0) * 1000
    except urllib.error.HTTPError as e:
        return e.code, e.read(), (time.time() - t0) * 1000
    except Exception as e:
        return None, str(e).encode(), (time.time() - t0) * 1000


def _pct(xs, q):
    if not xs:
        return None
    xs = sorted(xs)
    return round(xs[min(len(xs) - 1, int(len(xs) * q))], 1)


def bench(url, path, n, timeout):
    full = url.rstrip("/") + path
    lat, codes, bodies = [], {}, []
    for _ in range(n):
        st, body, ms = _req(full, timeout)
        lat.append(ms)
        codes[str(st)] = codes.get(str(st), 0) + 1
        bodies.append(body[:400])
    return {"url": full, "n": n, "codes": codes,
            "latency_ms": {"p50": _pct(lat, 0.5), "p95": _pct(lat, 0.95),
                           "max": round(max(lat), 1) if lat else None},
            "sample_body": bodies[-1].decode("utf-8", "replace")[:300]}


def deny_check(url, path, n, timeout):
    full = url.rstrip("/") + path
    lat, reasons, ok = [], set(), True
    for _ in range(n):
        st, body, ms = _req(full, timeout)
        lat.append(ms)
        if st != 503:
            ok = False
        try:
            doc = json.loads(body)
            reasons.update(doc.get("error", {}).get("reasons") or [])
            if doc.get("error", {}).get("code") != "llm_admission_denied":
                ok = False
        except Exception:
            ok = False
    return {"url": full, "n": n, "all_503_admission_denied": ok,
            "reasons": sorted(reasons),
            "max_latency_ms": round(max(lat), 1) if lat else None,
            "p95_latency_ms": _pct(lat, 0.95)}


def health(url):
    st, body, ms = _req(url.rstrip("/") + "/health", 30)
    try:
        doc = json.loads(body)
    except Exception:
        doc = {"raw": body[:500].decode("utf-8", "replace")}
    return {"status": st, "latency_ms": round(ms, 1), "health": doc}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--url")
    ap.add_argument("--health", dest="health_url")
    ap.add_argument("--path", default="/api/version")
    ap.add_argument("-n", type=int, default=20)
    ap.add_argument("--timeout", type=float, default=30)
    ap.add_argument("--deny-check", action="store_true")
    args = ap.parse_args()

    out = {}
    if args.health_url:
        out["health"] = health(args.health_url)
    if args.url:
        out["deny_check" if args.deny_check else "bench"] = (
            deny_check(args.url, args.path, args.n, args.timeout)
            if args.deny_check
            else bench(args.url, args.path, args.n, args.timeout))
    if not out:
        ap.error("need --url and/or --health")
    print(json.dumps(out, indent=2, sort_keys=True))


if __name__ == "__main__":
    sys.exit(main())
