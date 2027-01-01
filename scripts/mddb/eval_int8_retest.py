#!/usr/bin/env python3
"""int8+diskOnlyVectors A/B retest on the deduped devin-handoff bank.

Card: mddb-devin-handoff-int8-retest-deduped-corpus (follow-up to
MEM-3012/MEM-3645). The 2026-12-30 int8 flip failed top-10 Jaccard
(0.0-0.33) because int8 global calibration over ~137k near-duplicate
job/* vectors was too coarse. dedup-merge has since stamped the dup
corpus superseded; this script re-measures on the cleaned corpus.

Method (same as the 2026-12-30 run):
  - embed each query ONCE via the ollama proxy /api/embed (bge-m3 has no
    task prefix, so these vectors are bit-identical to what mddb's
    OllamaProvider produces for RoleQuery — see eval_algo_arms_qv.py);
  - run /v1/vector-search?queryVector=... topK=10 per algorithm arm —
    no server-side embed, immune to embed-proxy flakiness;
  - two filter arms per query:
      active — filterMeta {"status": ["active"]}  (consumer path; the
               dedup-merge gate and ada-voice memory_ops recall filter)
      all    — no meta filter                     (raw index view)
  - golden queries (handoff-evalset.json) are scored recall@10 vs
    expectedKeys under the active arm.

Usage:
  # flat baseline (before config flip):
  python3 eval_int8_retest.py --label flat-baseline \
      --out docs/reports/mddb-eval-2027-01-02/flat-baseline.json \
      --embed-cache docs/reports/mddb-eval-2027-01-02/embeddings.json
  # after int8+diskOnlyVectors flip + restart + index populate:
  python3 eval_int8_retest.py --label int8-after --algos flat,quantized \
      --out docs/reports/mddb-eval-2027-01-02/int8-after.json \
      --embed-cache docs/reports/mddb-eval-2027-01-02/embeddings.json
  # compare two captures -> per-query top-10 Jaccard table:
  python3 eval_int8_retest.py --compare flat-baseline.json int8-after.json
"""
import argparse
import json
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

MDDB = "http://100.102.134.91:11023/v1"
EMBED_URL = "http://100.102.134.91:11436"
COLLECTION = "ada-ha-bank-devin-handoff"
EMBED_MODEL = "bge-m3"
K = 10
REPO = Path(__file__).resolve().parents[2]
GOLDEN = REPO / "docs/reports/mddb-eval-2026-12-30/handoff-evalset.json"

# Same 8 probe queries as the 2026-12-30 qv-baseline run.
PROBE_QUERIES = [
    "dispatch outcome summary",
    "kanban card merge sweep",
    "session capture lesson",
    "mddb quantization recall",
    "devin dispatch worktree",
    "ada memory bank routing",
    "fleet job failure triage",
    "board api card comment",
]

FILTERS = {
    "active": {"status": ["active"]},
    "all": None,
}


def post(url, payload, timeout=180, retries=4, tag=""):
    data = json.dumps(payload).encode()
    req = urllib.request.Request(url, data=data, method="POST",
                                 headers={"Content-Type": "application/json"})
    last = None
    for attempt in range(retries + 1):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read())
        except urllib.error.HTTPError as e:
            body = e.read()[:300]
            return {"error": f"http {e.code}: {body.decode(errors='replace')}"}
        except Exception as e:
            last = e
            if attempt < retries:
                time.sleep(4 * (attempt + 1))
    return {"error": f"{tag}{last}"}


def embed_query(text, cache_path, retries=8):
    cache = {}
    if cache_path and cache_path.exists():
        cache = json.loads(cache_path.read_text())
    if text in cache:
        return cache[text]
    payload = {"model": EMBED_MODEL, "input": text}
    last = None
    for attempt in range(retries):
        try:
            req = urllib.request.Request(
                f"{EMBED_URL}/api/embed", data=json.dumps(payload).encode(),
                method="POST", headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=90) as resp:
                vec = json.loads(resp.read())["embeddings"][0]
            cache[text] = vec
            if cache_path:
                cache_path.parent.mkdir(parents=True, exist_ok=True)
                cache_path.write_text(json.dumps(cache))
            return vec
        except Exception as e:
            last = e
            print(f"    embed attempt {attempt+1} failed: {e}", flush=True)
            time.sleep(min(10 * (attempt + 1), 60))
    raise RuntimeError(f"embed failed after {retries} tries: {last}")


def vector_search(vec, algo, filter_name):
    payload = {"collection": COLLECTION, "queryVector": vec,
               "topK": K, "algorithm": algo}
    fm = FILTERS[filter_name]
    if fm is not None:
        payload["filterMeta"] = fm
    t0 = time.time()
    res = post(f"{MDDB}/vector-search", payload, timeout=180, retries=4,
               tag=f"vs {algo}/{filter_name} ")
    ms = round((time.time() - t0) * 1000)
    if res.get("error"):
        return {"error": res["error"], "ms": ms}
    results = res.get("results") or []
    keys, scored = [], []
    seen = set()
    for r in results:
        doc = r.get("document") or r.get("doc") or {}
        key = r.get("key") or doc.get("key")
        scored.append({"key": key, "score": r.get("score")})
        if key and key not in seen:
            seen.add(key)
            keys.append(key)
    return {"keys": keys, "scored": scored[:K], "total": res.get("total"),
            "ms": ms}


def recall_at_k(expected, keys, k=K):
    exp = set(expected)
    if not exp:
        return None
    return round(len(exp & set(keys[:k])) / len(exp), 3)


def cmd_capture(args):
    golden = json.loads(GOLDEN.read_text())
    queries = [{"id": f"probe-{i}", "query": q, "kind": "probe"}
               for i, q in enumerate(PROBE_QUERIES)]
    queries += [{"id": g["id"], "query": g["query"], "kind": "golden",
                 "expectedKeys": g.get("expectedKeys", [])}
                for g in golden]

    cache_path = Path(args.embed_cache) if args.embed_cache else None
    print(f"embedding {len(queries)} queries", flush=True)
    vecs = {}
    for q in queries:
        vecs[q["query"]] = embed_query(q["query"], cache_path)
    print(f"  dims={len(next(iter(vecs.values())))}", flush=True)

    algos = args.algos.split(",")
    filters = args.filters.split(",")
    out = {"label": args.label, "collection": COLLECTION, "k": K,
           "at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
           "algos": algos, "filters": filters, "queries": {}}

    for q in queries:
        row = {"query": q["query"], "kind": q["kind"],
               "expectedKeys": q.get("expectedKeys", []), "arms": {}}
        for algo in algos:
            for fname in filters:
                arm = f"{algo}-{fname}"
                r = vector_search(vecs[q["query"]], algo, fname)
                entry = dict(r)
                if "keys" in entry:
                    entry["recall"] = recall_at_k(
                        q.get("expectedKeys", []), entry["keys"])
                row["arms"][arm] = entry
                tag = (f"r={entry['recall']}" if entry.get("recall") is not None
                       else f"n={len(entry.get('keys', []))}")
                print(f"  {q['id']:28s} {arm:16s} {tag} {entry.get('ms','?')}ms",
                      flush=True)
        out["queries"][q["id"]] = row

    # golden recall summary under active filter per algo
    golden_ids = [q["id"] for q in queries if q["kind"] == "golden"]
    out["goldenRecall"] = {}
    for algo in algos:
        for fname in filters:
            arm = f"{algo}-{fname}"
            vals = [out["queries"][qid]["arms"][arm].get("recall")
                    for qid in golden_ids]
            vals = [v for v in vals if v is not None]
            out["goldenRecall"][arm] = round(sum(vals) / len(vals), 3) \
                if vals else None
    print("golden recall:", json.dumps(out["goldenRecall"]), flush=True)

    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(out, indent=1) + "\n")
    print(f"wrote {args.out}", flush=True)
    return 0


def jaccard(a, b):
    sa, sb = set(a), set(b)
    u = len(sa | sb)
    return round(len(sa & sb) / u, 4) if u else 1.0


def cmd_compare(args):
    base = json.loads(Path(args.base).read_text())
    after = json.loads(Path(args.after).read_text())
    bq, aq = base["queries"], after["queries"]
    # pair arms present in both captures
    arm_pairs = []
    for bid, brow in bq.items():
        for barm, bent in brow["arms"].items():
            arow = aq.get(bid)
            if not arow or barm not in arow["arms"]:
                continue
            akeys = arow["arms"][barm].get("keys") or []
            bkeys = bent.get("keys") or []
            if not akeys and not bkeys:
                continue
            arm_pairs.append((bid, barm, jaccard(bkeys, akeys)))
    # aggregate per arm
    per_arm = {}
    for bid, barm, j in arm_pairs:
        per_arm.setdefault(barm, []).append((bid, j))
    report = {"base": args.base, "after": args.after, "perArm": {}}
    for barm, rows in sorted(per_arm.items()):
        js = [j for _, j in rows]
        report["perArm"][barm] = {
            "mean": round(sum(js) / len(js), 4),
            "min": min(js),
            "queries": {bid: j for bid, j in rows},
        }
        print(f"{barm:18s} mean={report['perArm'][barm]['mean']:.4f} "
              f"min={min(js):.4f}")
        for bid, j in sorted(rows, key=lambda x: x[1]):
            print(f"    {j:.4f}  {bid}")
    Path(args.out).parent.mkdir(parents=True, exist_ok=True) if args.out else None
    if args.out:
        Path(args.out).write_text(json.dumps(report, indent=1) + "\n")
        print(f"wrote {args.out}")
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--label", default="capture")
    ap.add_argument("--out", default="")
    ap.add_argument("--algos", default="flat")
    ap.add_argument("--filters", default="active,all")
    ap.add_argument("--embed-cache", default="")
    ap.add_argument("--compare", nargs=2, metavar=("BASE", "AFTER"))
    ap.add_argument("--base", default="")
    ap.add_argument("--after", default="")
    args = ap.parse_args()
    if args.compare:
        args.base, args.after = args.compare
        args.out = args.out or ""
        return cmd_compare(args)
    if not args.out:
        ap.error("--out required for capture mode")
    return cmd_capture(args)


if __name__ == "__main__":
    sys.exit(main())
