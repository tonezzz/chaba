#!/usr/bin/env python3
"""bench-retrieval-mddb-weaviate.py — retrieval bench: mddb-semantic vs
weaviate-hybrid, recall@5 + latency (card
retrieval-bench-mddb-semantic-vs-weaviat-896911; plan item 4 of
docs/kb/jev-weaviate-architecture-assessment.md).

Arms (same queries, known-item qrels — fixtures/bench-retrieval-
mddb-weaviate.json):

  mddb    fan-out POST :11027/v1/vector-search (text query — includes the
          server-side embed, i.e. the path a user actually hits) over the
          content collections: ada-cms-pages + kb-* + infrastructure-ssot
          + chaba-docs. Hits merged by score, deduped to doc level.
  weaviate POST :5000/embed-single (all-MiniLM-L6-v2, 384d) then GraphQL
          hybrid search alpha=0.5 on SSOTDocument. No ada-cms-pages
          counterpart exists — cms-subset queries are mddb-only and
          reported as a coverage gap, not a recall miss.

Scoring: recall@5 = relevant doc in top-5 deduped docs; MRR over the
ranked doc list; p50/p95 wall latency per arm, split by subset/lang.

Usage:
  python3 scripts/bench-retrieval-mddb-weaviate.py                # run + report
  python3 scripts/bench-retrieval-mddb-weaviate.py --no-publish   # skip MDDB doc
  python3 scripts/bench-retrieval-mddb-weaviate.py --limit 10     # smoke

Env overrides: MDDB_CMS_URL (default http://100.102.134.91:11027),
WEAVIATE_URL (http://100.123.163.11:8084), EMBED_URL
(http://100.123.163.11:5000), MDDB_OPS_URL (http://100.123.163.11:11025),
BENCH_INVENTORY_DIR (default data/bench-retrieval — rebuilt via
bench-retrieval-inventory.py when absent).
"""
import argparse
import concurrent.futures as cf
import json
import math
import os
import statistics
import sys
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "weaviate"))
from hit_dedupe import dedupe_hits  # noqa: E402

REPO = Path(__file__).resolve().parent.parent
MDDB = os.environ.get("MDDB_CMS_URL", "http://100.102.134.91:11027").rstrip("/")
MDDB_OPS = os.environ.get("MDDB_OPS_URL", "http://100.123.163.11:11025").rstrip("/")
WV = os.environ.get("WEAVIATE_URL", "http://100.123.163.11:8084").rstrip("/")
EMBED = os.environ.get("EMBED_URL", "http://100.123.163.11:5000").rstrip("/")
INV_DIR = Path(os.environ.get("BENCH_INVENTORY_DIR",
                              REPO / "data" / "bench-retrieval"))
FIXTURE = REPO / "fixtures" / "bench-retrieval-mddb-weaviate.json"
OUT_JSON = REPO / "data" / "bench-retrieval" / "bench-results.json"
OUT_MD = REPO / "reports" / "bench-retrieval-mddb-vs-weaviate-2026-12-23.md"
REPO_PREFIX = "/home/tony/CascadeProjects/chaba/"

# :11027 content plane — the collections holding the shared repo-doc
# corpus plus ada-cms-pages (card: "ada-cms-pages + kb collections").
MDDB_COLLECTIONS = [
    "ada-cms-pages", "infrastructure-ssot", "kb-development", "kb-features",
    "kb-operations", "kb-system", "chaba-docs",
]
TOPK_MERGE = 15         # per-collection candidates before doc-level merge
                        # (matches memory_ops.memory_search topK=15)
WV_LIMIT = 30           # hybrid hits before doc-level dedupe
ALPHA = 0.5

# Subset -> which arms can score it. "cms" is mddb-only (weaviate has no
# ada-cms-pages collection); "kanban" is weaviate-only (sync-ssot-to-mddb
# EXCLUDE_PREFIXES drops kanban/cards + card-archive). Everything else
# runs both arms.
MDDB_ONLY_SUBSETS = {"cms"}
WEAVIATE_ONLY_SUBSETS = {"kanban"}


def post(url, payload, timeout=120):
    req = urllib.request.Request(
        url, data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


# ------------------------------------------------------------------ arms
def mddb_search_one(collection, query):
    t0 = time.time()
    try:
        d = post(f"{MDDB}/v1/vector-search",
                 {"collection": collection, "query": query,
                  "topK": TOPK_MERGE, "limit": TOPK_MERGE,
                  "includeContent": False}, timeout=60)
        wall = (time.time() - t0) * 1000
        stats = d.get("searchStats") or {}
        hits = []
        for x in (d.get("results") or []):
            doc = x.get("document") or {}
            hits.append({"key": doc.get("key"), "score": x.get("score") or 0,
                         "collection": collection})
        return {"collection": collection, "ok": True, "wall_ms": wall,
                "server_ms": stats.get("durationMs"), "hits": hits,
                "model": d.get("model")}
    except Exception as e:
        return {"collection": collection, "ok": False,
                "wall_ms": (time.time() - t0) * 1000, "error": str(e)}


def mddb_arm(query):
    """Parallel fan-out over MDDB_COLLECTIONS; merge by score."""
    t0 = time.time()
    with cf.ThreadPoolExecutor(max_workers=len(MDDB_COLLECTIONS)) as ex:
        per = list(ex.map(lambda c: mddb_search_one(c, query),
                          MDDB_COLLECTIONS))
    wall = (time.time() - t0) * 1000
    merged = []
    for r in per:
        merged.extend(r.get("hits") or [])
    merged.sort(key=lambda h: -(h.get("score") or 0))
    server_ms = [r["server_ms"] for r in per if r.get("server_ms") is not None]
    return {"wall_ms": wall,
            "server_ms_max": max(server_ms) if server_ms else None,
            "per_collection": [{"collection": r["collection"], "ok": r["ok"],
                                "wall_ms": round(r["wall_ms"], 1),
                                "server_ms": r.get("server_ms"),
                                "error": r.get("error"),
                                "n": len(r.get("hits") or [])}
                               for r in per],
            "raw_hits": merged[:40]}


def embed_query(text):
    t0 = time.time()
    d = post(f"{EMBED}/embed-single", {"text": text}, timeout=60)
    emb_ms = (time.time() - t0) * 1000
    vec = d.get("embedding")
    if not vec:
        raise RuntimeError(f"embed-single returned no embedding: {str(d)[:200]}")
    return vec, emb_ms


def weaviate_arm(query):
    vec, emb_ms = embed_query(query)
    t0 = time.time()
    gql = ("{ Get { SSOTDocument(hybrid: {query: %s, vector: %s, alpha: %s}, "
           "limit: %d) { path title lastModified _additional { score } } } }"
           % (json.dumps(query), json.dumps(vec), ALPHA, WV_LIMIT))
    d = post(f"{WV}/v1/graphql", {"query": gql}, timeout=60)
    q_ms = (time.time() - t0) * 1000
    if d.get("errors"):
        raise RuntimeError("; ".join(e.get("message", "?")
                                     for e in d["errors"]))
    objs = ((d.get("data") or {}).get("Get") or {}).get("SSOTDocument") or []
    hits = []
    for o in objs:
        p = o.get("path") or ""
        rel = p[len(REPO_PREFIX):] if p.startswith(REPO_PREFIX) else p
        sc = (o.get("_additional") or {}).get("score") or 0
        try:
            sc = float(sc)
        except (TypeError, ValueError):
            sc = 0.0
        hits.append({"path": rel, "title": o.get("title"), "score": sc,
                     "lastModified": o.get("lastModified") or ""})
    return {"wall_ms": emb_ms + q_ms, "embed_ms": emb_ms, "query_ms": q_ms,
            "raw_hits": hits}


# ------------------------------------------------------------- scoring
def load_inventory():
    mddb_docs = json.loads((INV_DIR / "mddb-docs.json").read_text())
    # key -> canonical docref per collection
    key2ref = {}
    for coll, docs in mddb_docs.items():
        for key, d in docs.items():
            rp = d.get("rel_path")
            key2ref[(coll, key)] = ("path:" + rp) if rp else ("cms:" + key)
    return key2ref


def mddb_docrefs(arm_result, key2ref):
    """Dedupe raw hits to docrefs, best score first."""
    best = {}
    for h in arm_result["raw_hits"]:
        ref = key2ref.get((h["collection"], h["key"]))
        if not ref:
            ref = f"mddb:{h['collection']}/{h['key']}"
        if ref not in best or (h.get("score") or 0) > best[ref]:
            best[ref] = h.get("score") or 0
    ranked = sorted(best.items(), key=lambda kv: -kv[1])
    return [r for r, _ in ranked]


def weaviate_docrefs(arm_result):
    # Recurring-title collapse (OPS-3762): same post-processing as the
    # search_kb MCP wrapper so the bench measures what agents see —
    # N identical-title siblings (focus-inbox events, spec-gap cards,
    # dispatch outcomes) fold to the newest doc per (title, dir).
    deduped, collapsed = dedupe_hits(arm_result["raw_hits"])
    arm_result["dedup_collapsed"] = collapsed
    best = {}
    for h in deduped:
        ref = "path:" + h["path"]
        if ref not in best or h["score"] > best[ref]:
            best[ref] = h["score"]
    ranked = sorted(best.items(), key=lambda kv: -kv[1])
    return [r for r, _ in ranked]


def qrel_refs(q):
    if q["subset"] == "cms":
        return {"cms:" + k for k in q["relevant"]}
    return {"path:" + k for k in q["relevant"]}


def score(ranked_refs, rel_refs):
    seen = []
    for r in ranked_refs:
        if r not in seen:
            seen.append(r)
    top5 = seen[:5]
    hit5 = any(r in rel_refs for r in top5)
    rr = 0.0
    for i, r in enumerate(seen, 1):
        if r in rel_refs:
            rr = 1.0 / i
            break
    return {"hit@5": bool(hit5), "mrr": rr,
            "rank": next((i for i, r in enumerate(seen, 1)
                          if r in rel_refs), None),
            "top5": top5}


def pct(vals, p):
    if not vals:
        return None
    s = sorted(vals)
    k = max(0, min(len(s) - 1, math.ceil(p / 100 * len(s)) - 1))
    return s[k]


def summarize(rows, arm):
    lat = [r[arm]["wall_ms"] for r in rows
           if r.get(arm) and r[arm].get("wall_ms") is not None]
    hits = [r[arm]["score"]["hit@5"] for r in rows
            if r.get(arm) and r[arm].get("scored")]
    mrrs = [r[arm]["score"]["mrr"] for r in rows
            if r.get(arm) and r[arm].get("scored")]
    return {"n": len(hits), "recall@5": (sum(hits) / len(hits)) if hits else None,
            "mrr": (sum(mrrs) / len(mrrs)) if mrrs else None,
            "p50_ms": pct(lat, 50), "p95_ms": pct(lat, 95),
            "mean_ms": round(statistics.mean(lat), 1) if lat else None}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--fixture", default=str(FIXTURE))
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--no-publish", action="store_true")
    ap.add_argument("--out", default=str(OUT_JSON))
    args = ap.parse_args()

    queries = json.loads(Path(args.fixture).read_text())["queries"]
    if args.limit:
        queries = queries[:args.limit]
    key2ref = load_inventory()

    rows = []
    for i, q in enumerate(queries):
        row = {"id": q["id"], "subset": q["subset"], "lang": q["lang"],
               "query": q["query"], "relevant": q["relevant"]}
        rel = qrel_refs(q)

        if q["subset"] in WEAVIATE_ONLY_SUBSETS:
            row["mddb"] = {"skipped": "corpus not in mddb", "scored": False}
        else:
            m = mddb_arm(q["query"])
            refs = mddb_docrefs(m, key2ref)
            row["mddb"] = {"wall_ms": round(m["wall_ms"], 1),
                           "server_ms_max": m["server_ms_max"],
                           "score": score(refs, rel), "ranked": refs[:10],
                           "per_collection": m["per_collection"]}
            row["mddb"]["scored"] = True

        if q["subset"] in MDDB_ONLY_SUBSETS:
            row["weaviate"] = {"skipped": "no ada-cms-pages corpus", "scored": False}
        else:
            try:
                w = weaviate_arm(q["query"])
                wrefs = weaviate_docrefs(w)
                row["weaviate"] = {
                    "wall_ms": round(w["wall_ms"], 1),
                    "embed_ms": round(w["embed_ms"], 1),
                    "query_ms": round(w["query_ms"], 1),
                    "score": score(wrefs, rel), "ranked": wrefs[:10]}
                row["weaviate"]["scored"] = True
            except Exception as e:
                row["weaviate"] = {"error": str(e), "scored": False}

        rows.append(row)
        ms = (row.get("mddb") or {}).get("score") or {}
        ws = (row.get("weaviate") or {}).get("score") or {}
        print(f"[{i+1}/{len(queries)}] {q['id']} {q['subset']}/{q['lang']} "
              f"mddb hit={ms.get('hit@5','-')} rank={ms.get('rank','-')} "
              f"{(row.get('mddb') or {}).get('wall_ms','-')}ms | "
              f"wv hit={ws.get('hit@5','-')} "
              f"{(row.get('weaviate') or {}).get('wall_ms','-')}ms",
              flush=True)

    # ---- aggregate ----
    def group(rows, key):
        out = {}
        for k in sorted({r[key] for r in rows}):
            sub = [r for r in rows if r[key] == k]
            out[k] = {"mddb": summarize(sub, "mddb"),
                      "weaviate": summarize(sub, "weaviate")}
        return out

    result = {
        "card": "retrieval-bench-mddb-semantic-vs-weaviat-896911",
        "ran_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "fixture": str(FIXTURE),
        "arms": {
            "mddb": {"url": MDDB,
                     "collections": MDDB_COLLECTIONS,
                     "topK_per_collection": TOPK_MERGE,
                     "model": "bge-m3 (server-side embed via embed-pool)"},
            "weaviate": {"url": WV, "collection": "SSOTDocument",
                         "alpha": ALPHA, "embed": f"{EMBED} all-MiniLM-L6-v2 384d",
                         "limit": WV_LIMIT}},
        "n_queries": len(rows),
        "overall": {"mddb": summarize(rows, "mddb"),
                    "weaviate": summarize(rows, "weaviate")},
        "by_subset": group(rows, "subset"),
        "by_lang": group(rows, "lang"),
        "rows": rows,
    }
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(result, indent=1, ensure_ascii=False))
    print(f"\nwrote {args.out}")

    # ---- markdown report ----
    o = result["overall"]
    sh = result["by_subset"].get("shared") or {
        "mddb": summarize([], "mddb"), "weaviate": summarize([], "weaviate")}
    md = f"""# Retrieval bench — mddb-semantic vs weaviate-hybrid ({result['ran_at']})

Card `retrieval-bench-mddb-semantic-vs-weaviat-896911` · fixture
`fixtures/bench-retrieval-mddb-weaviate.json` (62 queries: 50 shared-corpus
known-item + 12 ada-cms-pages) · raw results `data/bench-retrieval/bench-results.json`.

## Arms

| arm | endpoint | corpus | query path |
|---|---|---|---|
| mddb | `{MDDB}/v1/vector-search` × {len(MDDB_COLLECTIONS)} collections | ada-cms-pages, infrastructure-ssot, kb-*, chaba-docs | text query → server-side embed (bge-m3 via embed-pool) + int8 quantized search + oversample=10 rescore |
| weaviate | `{WV}/v1/graphql` hybrid α={ALPHA} on `SSOTDocument` | repo docs only (ssot/kb/docs/session — **no ada-cms-pages**) | client embeds via `{EMBED}/embed-single` (all-MiniLM-L6-v2 384d, CPU) + BM25⊕vector |

## Results — all scored queries

| arm | n | recall@5 | MRR | p50 ms | p95 ms | mean ms |
|---|---|---|---|---|---|---|
| mddb | {o['mddb']['n']} | {o['mddb']['recall@5']} | {o['mddb']['mrr']} | {o['mddb']['p50_ms']} | {o['mddb']['p95_ms']} | {o['mddb']['mean_ms']} |
| weaviate | {o['weaviate']['n']} | {o['weaviate']['recall@5']} | {o['weaviate']['mrr']} | {o['weaviate']['p50_ms']} | {o['weaviate']['p95_ms']} | {o['weaviate']['mean_ms']} |

## Shared corpus only (the apples-to-apples subset, n=50)

| arm | recall@5 | MRR | p50 ms | p95 ms |
|---|---|---|---|---|
| mddb | {sh['mddb']['recall@5']} | {sh['mddb']['mrr']} | {sh['mddb']['p50_ms']} | {sh['mddb']['p95_ms']} |
| weaviate | {sh['weaviate']['recall@5']} | {sh['weaviate']['mrr']} | {sh['weaviate']['p50_ms']} | {sh['weaviate']['p95_ms']} |

## By language

| lang | arm | n | recall@5 | p50 ms | p95 ms |
|---|---|---|---|---|---|
"""
    for lang, g in result["by_lang"].items():
        for arm in ("mddb", "weaviate"):
            s = g[arm]
            md += (f"| {lang} | {arm} | {s['n']} | {s['recall@5']} | "
                   f"{s['p50_ms']} | {s['p95_ms']} |\n")
    md += """
## Notes

- **Coverage asymmetry**: weaviate `SSOTDocument` has no ada-cms-pages
  equivalent (~2k CMS docs on mddb). The 12 cms-subset queries are scored
  mddb-only; they quantify the gap Weaviate would need a new collection
  to close.
- **Latency caveat**: mddb wall time is dominated by the server-side
  query embed through the degraded embed-pool (embed-pool-shim →
  tony-omen ollama; see ops-embed-pool-degraded-to-single-upstre-ba85be).
  `server_ms_max` per row isolates the pure search share.
- **Cost**: both arms are self-hosted — marginal $0. mddb embed burns
  tony-omen GPU time; weaviate MiniLM is CPU on idc02.
- Known-item proxy: relevant = the single source doc per query; recall@5
  measures "can the system surface the doc this query was written from".
"""
    OUT_MD.parent.mkdir(parents=True, exist_ok=True)
    OUT_MD.write_text(md)
    print(f"wrote {OUT_MD}")

    if not args.no_publish:
        publish(result)


def publish(result):
    from datetime import datetime
    now = datetime.now().astimezone()
    ts = now.strftime("%Y%m%d-%H%M%S")
    o = result["overall"]
    sh = result["by_subset"].get("shared") or {
        "mddb": summarize([], "mddb"), "weaviate": summarize([], "weaviate")}
    payload = {
        "card": result["card"], "n_queries": result["n_queries"],
        "mddb": o["mddb"], "weaviate": o["weaviate"],
        "shared_mddb": sh["mddb"], "shared_weaviate": sh["weaviate"],
        "by_lang": result["by_lang"], "ran_at": result["ran_at"],
        "report": str(OUT_MD), "raw": str(OUT_JSON)}
    md = f"""# Retrieval bench — mddb vs weaviate ({now:%Y-%m-%d %H:%M})

kind:benchmark · suite `retrieval-bench` · card
`retrieval-bench-mddb-semantic-vs-weaviat-896911` · n={result['n_queries']}
queries (50 shared-corpus + 12 ada-cms-pages, known-item qrels, EN/TH mix).

## Headline (shared corpus, n=50)

| arm | recall@5 | MRR | p50 | p95 |
|---|---|---|---|---|
| mddb :11027 vector-search ×7 collections | {sh['mddb']['recall@5']} | {sh['mddb']['mrr']} | {sh['mddb']['p50_ms']}ms | {sh['mddb']['p95_ms']}ms |
| weaviate :8084 hybrid α=0.5 SSOTDocument | {sh['weaviate']['recall@5']} | {sh['weaviate']['mrr']} | {sh['weaviate']['p50_ms']}ms | {sh['weaviate']['p95_ms']}ms |

All-queries (incl. 12 cms-only, mddb-scored): mddb recall@5
{o['mddb']['recall@5']} p50 {o['mddb']['p50_ms']}ms — weaviate N/A on cms
(no collection; coverage gap).

By lang: """ + "; ".join(
        f"{lang} mddb r@5={g['mddb']['recall@5']}/wv={g['weaviate']['recall@5']}"
        for lang, g in result["by_lang"].items()) + f"""

Full report: `{OUT_MD}` · raw: `{OUT_JSON}` · fixture:
`fixtures/bench-retrieval-mddb-weaviate.json` · runner:
`scripts/bench-retrieval-mddb-weaviate.py`.

```json
{json.dumps(payload, indent=2, ensure_ascii=False)}
```
"""
    key = f"bench/retrieval-mddb-vs-weaviate-{ts}"
    post(f"{MDDB_OPS}/v1/add", {
        "collection": "ada-ha-scenario-reports", "key": key, "lang": "en",
        "contentMd": md,
        "meta": {"kind": ["benchmark"], "suite": ["retrieval-bench"],
                 "engine": ["mddb-vs-weaviate"],
                 "card": [result["card"]],
                 "score": [f"{sh['mddb']['recall@5']:.4f}"],
                 "champ_score": [f"{sh['weaviate']['recall@5']:.4f}"],
                 "p50_ms": [str(sh["mddb"]["p50_ms"])],
                 "p95_ms": [str(sh["mddb"]["p95_ms"])],
                 "ts": [now.isoformat(timespec="seconds")]}})
    print(f"[publish] {key} -> {MDDB_OPS}/v1/add")


if __name__ == "__main__":
    main()
