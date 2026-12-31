#!/usr/bin/env python3
"""Probe MDDB collections for mixed/legacy 768-dim vs 1024-dim (bge-m3) vectors.

sq/sq4/pq/opq sameDimension() only detects collections whose MAJORITY vector
dimension is 768. Probing algorithm=flat with queryVector@768 vs @1024 and
threshold=-1.0 + topK=1000 surfaces BOTH majority-768 and minority-768
collections (since flat gates per-vector and skips mismatched dimensions).

Examples:
    python3 scripts/mddb/probe-vector-dims.py
    python3 scripts/mddb/probe-vector-dims.py --collection ada-ha-bank-devin-tony --fail-on-768
    python3 scripts/mddb/probe-vector-dims.py --json
"""
import argparse
import json
import sys
import urllib.error
import urllib.request


def get_json(url: str, timeout: int = 30) -> dict:
    with urllib.request.urlopen(url, timeout=timeout) as resp:
        return json.loads(resp.read())


def post_json(url: str, payload: dict, timeout: int = 30) -> dict:
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read())


def fetch_probe_vector(embed_url: str, model: str, text: str) -> list[float]:
    d = post_json(
        f"{embed_url.rstrip('/')}/api/embed",
        {"model": model, "input": text},
        timeout=60,
    )
    embs = d.get("embeddings") or []
    if not embs:
        raise RuntimeError(f"empty embeddings from {embed_url}: {d}")
    return embs[0]


def probe_collection(base_v1: str, collection: str, v768: list[float],
                     v1024: list[float], top_k: int) -> dict:
    out = {"collection": collection}
    for label, vec in (("dim768", v768), ("dim1024", v1024)):
        try:
            d = post_json(
                f"{base_v1}/vector-search",
                {
                    "collection": collection,
                    "queryVector": vec,
                    "topK": top_k,
                    "algorithm": "flat",
                    "threshold": -1.0,
                },
                timeout=30,
            )
            results = d.get("results") or []
            out[label] = int(d.get("total") if d.get("total") is not None else len(results))
            out[f"{label}_sample"] = [
                (r.get("document") or {}).get("key") for r in results[:3]
            ]
        except urllib.error.HTTPError as exc:
            out[label] = None
            out[f"{label}_error"] = f"HTTP {exc.code}"
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description="Probe MDDB vector dimensions (@768 vs @1024)")
    ap.add_argument("--base", default="http://100.102.134.91:11023",
                    help="MDDB base URL (default: http://100.102.134.91:11023)")
    ap.add_argument("--embed-url", default="http://100.102.134.91:11436",
                    help="Ollama/shim embed URL (default: http://100.102.134.91:11436)")
    ap.add_argument("--model", default="bge-m3")
    ap.add_argument("--top-k", type=int, default=1000)
    ap.add_argument("--collection", action="append",
                    help="Specific collection to probe (repeatable; default: all)")
    ap.add_argument("--fail-on-768", action="store_true",
                    help="Exit 1 if any probed collection returns @768 > 0")
    ap.add_argument("--json", action="store_true", dest="as_json",
                    help="Emit JSON output")
    args = ap.parse_args()

    base_v1 = f"{args.base.rstrip('/').removesuffix('/v1')}/v1"
    emb = fetch_probe_vector(args.embed_url, args.model, "mddb vector dimension probe")
    if len(emb) != 1024:
        print(f"expected 1024-dim embedding from {args.model}, got {len(emb)}",
              file=sys.stderr)
        return 2
    v768 = emb[:768]

    stats = get_json(f"{base_v1}/stats", timeout=30)
    doc_counts = {
        c["name"]: int(c.get("documentCount") or 0)
        for c in (stats.get("collections") or [])
        if c.get("name")
    }
    targets = args.collection or sorted(doc_counts)

    rows = []
    for coll in targets:
        row = probe_collection(base_v1, coll, v768, emb, args.top_k)
        row["docs"] = doc_counts.get(coll)
        rows.append(row)

    legacy = [r for r in rows if (r.get("dim768") or 0) > 0]
    if args.as_json:
        print(json.dumps({"base": base_v1, "results": rows,
                          "legacy_768": [r["collection"] for r in legacy]}, indent=2))
    else:
        for r in rows:
            d768 = str(r["dim768"]) if r["dim768"] is not None else r.get("dim768_error", "ERR")
            d1024 = str(r["dim1024"]) if r["dim1024"] is not None else r.get("dim1024_error", "ERR")
            flag = "  <-- LEGACY 768" if (r.get("dim768") or 0) > 0 else ""
            docs = f"{r['docs']:6d}" if r["docs"] is not None else "     ?"
            print(f"{r['collection']:35s} docs={docs} @768={d768:>6s} @1024={d1024:>6s}{flag}")
        print(f"\nCollections with >0 @768 hits ({len(legacy)}): {[r['collection'] for r in legacy]}")

    if args.fail_on_768 and legacy:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
