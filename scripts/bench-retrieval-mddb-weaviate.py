#!/usr/bin/env python3
"""bench-retrieval-mddb-weaviate.py — retrieval bench: mddb-semantic vs
weaviate-hybrid, recall@5 + latency (cards
retrieval-bench-mddb-semantic-vs-weaviat-896911 &
weaviate-cms-pages-bench-arm-mddb-export).

Arms (same queries, known-item qrels — fixtures/bench-retrieval-
mddb-weaviate.json):

  mddb          fan-out POST :11027/v1/vector-search (text query —
                includes server-side embed via embed-pool).
                - shared subset: 7 content collections
                  (ada-cms-pages + infrastructure-ssot + kb-* + chaba-docs).
                - cms subset: all 4 ada-cms-pages* collections
                  (ada-cms-pages, -kk, -kk-dev, -mn), deduped to
                  (collection, key, lang).
  weaviate      POST :5000/embed-single (all-MiniLM-L6-v2, 384d) then
                GraphQL hybrid search alpha=0.5 on SSOTDocument
                (shared/kanban subsets).
  weaviate-cms  same :5000/embed-single path then GraphQL hybrid search
                alpha=0.5 on CMSPage (cms subset), deduped to
                (collection, key, lang).

Scoring: recall@5 = relevant doc in top-5 deduped docs; MRR over the
ranked doc list; p50/p95 wall latency per arm, split by subset/lang.

Usage:
  python3 scripts/bench-retrieval-mddb-weaviate.py                # run + report
  python3 scripts/bench-retrieval-mddb-weaviate.py --no-publish   # skip MDDB doc
  python3 scripts/bench-retrieval-mddb-weaviate.py --subset cms   # cms subset only
  python3 scripts/bench-retrieval-mddb-weaviate.py --limit 10     # smoke

Env overrides: MDDB_CMS_URL (default http://100.102.134.91:11027),
WEAVIATE_URL (http://100.123.163.11:8084), EMBED_URL
(http://100.123.163.11:5000), MDDB_OPS_URL (http://100.123.163.11:11025),
BENCH_INVENTORY_DIR (default data/bench-retrieval — rebuilt via
bench-retrieval-inventory.py when absent).
"""
import argparse
import concurrent.futures as cf
import datetime
import json
import math
import os
import statistics
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "weaviate"))
from hit_dedupe import dedupe_hits, normalize_title, path_group_key  # noqa: E402

REPO = Path(__file__).resolve().parent.parent
MDDB = os.environ.get("MDDB_CMS_URL", "http://100.102.134.91:11027").rstrip("/")
MDDB_OPS = os.environ.get("MDDB_OPS_URL", "http://100.123.163.11:11025").rstrip("/")
WV = os.environ.get("WEAVIATE_URL", "http://100.123.163.11:8084").rstrip("/")
EMBED = os.environ.get("EMBED_URL", "http://100.123.163.11:5000").rstrip("/")
INV_DIR = Path(os.environ.get("BENCH_INVENTORY_DIR",
                              REPO / "data" / "bench-retrieval"))
FIXTURE = REPO / "fixtures" / "bench-retrieval-mddb-weaviate.json"
TODAY = datetime.date.today().isoformat()
OUT_JSON = REPO / "docs" / "reports" / f"bench-retrieval-cms-pages-{TODAY}.json"
OUT_MD = REPO / "docs" / "reports" / f"bench-retrieval-cms-pages-{TODAY}.md"
REPO_PREFIX = "/home/tony/CascadeProjects/chaba/"

# :11027 content plane — the collections holding the shared repo-doc
# corpus plus ada-cms-pages.
MDDB_COLLECTIONS = [
    "ada-cms-pages", "infrastructure-ssot", "kb-development", "kb-features",
    "kb-operations", "kb-system", "chaba-docs",
]
MDDB_CMS_COLLECTIONS = [
    "ada-cms-pages", "ada-cms-pages-kk", "ada-cms-pages-kk-dev",
    "ada-cms-pages-mn",
]
TOPK_MERGE = 15         # per-collection candidates before doc-level merge
                        # (matches memory_ops.memory_search topK=15)
WV_LIMIT = 30           # hybrid hits before doc-level dedupe
ALPHA = 0.5

# Subset -> which arms skip it. "cms" now runs both mddb (4 CMS
# collections) and weaviate-cms (CMSPage); "kanban" is weaviate-only.
MDDB_ONLY_SUBSETS = set()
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
            hits.append({"key": doc.get("key"),
                         "lang": doc.get("lang") or "en",
                         "id": doc.get("id") or "",
                         "score": x.get("score") or 0,
                         "collection": collection})
        return {"collection": collection, "ok": True, "wall_ms": wall,
                "server_ms": stats.get("durationMs"), "hits": hits,
                "model": d.get("model")}
    except Exception as e:
        return {"collection": collection, "ok": False,
                "wall_ms": (time.time() - t0) * 1000, "error": str(e)}


def mddb_arm(query, collections=None):
    """Parallel fan-out over MDDB collections; merge by score."""
    colls = collections or MDDB_COLLECTIONS
    t0 = time.time()
    with cf.ThreadPoolExecutor(max_workers=len(colls)) as ex:
        per = list(ex.map(lambda c: mddb_search_one(c, query), colls))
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
            "raw_hits": merged[:60]}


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


def weaviate_cms_arm(query):
    vec, emb_ms = embed_query(query)
    t0 = time.time()
    gql = ("{ Get { CMSPage(hybrid: {query: %s, vector: %s, alpha: %s}, "
           "limit: %d) { path key collection lang title updated "
           "_additional { score } } } }"
           % (json.dumps(query), json.dumps(vec), ALPHA, WV_LIMIT))
    d = post(f"{WV}/v1/graphql", {"query": gql}, timeout=60)
    q_ms = (time.time() - t0) * 1000
    if d.get("errors"):
        raise RuntimeError("; ".join(e.get("message", "?")
                                     for e in d["errors"]))
    objs = ((d.get("data") or {}).get("Get") or {}).get("CMSPage") or []
    hits = []
    for o in objs:
        sc = (o.get("_additional") or {}).get("score") or 0
        try:
            sc = float(sc)
        except (TypeError, ValueError):
            sc = 0.0
        hits.append({
            "collection": o.get("collection") or "",
            "key": o.get("key") or "",
            "lang": o.get("lang") or "en",
            "path": o.get("path") or "",
            "title": o.get("title") or "",
            "score": sc,
        })
    return {"wall_ms": emb_ms + q_ms, "embed_ms": emb_ms, "query_ms": q_ms,
            "raw_hits": hits}


# ------------------------------------------------------------- scoring
def load_inventory():
    inv_file = INV_DIR / "mddb-docs.json"
    if not inv_file.exists():
        return {}
    mddb_docs = json.loads(inv_file.read_text())
    key2ref = {}
    for coll, docs in mddb_docs.items():
        for key, d in docs.items():
            rp = d.get("rel_path")
            if rp:
                key2ref[(coll, key)] = "path:" + rp
    return key2ref


def mddb_docrefs(arm_result, key2ref, subset):
    """Dedupe raw hits to docrefs, best score first."""
    best = {}
    for h in arm_result["raw_hits"]:
        coll = h["collection"]
        key = h["key"]
        lang = h.get("lang") or "en"
        if subset == "cms" or coll.startswith("ada-cms-pages"):
            ref = f"cms:{coll}|{key}|{lang}"
        else:
            ref = key2ref.get((coll, key)) or f"mddb:{coll}/{key}"
        if ref not in best or (h.get("score") or 0) > best[ref]:
            best[ref] = h.get("score") or 0
    ranked = sorted(best.items(), key=lambda kv: -kv[1])
    return [r for r, _ in ranked]


def weaviate_docrefs(arm_result):
    deduped, collapsed = dedupe_hits(arm_result["raw_hits"])
    arm_result["dedup_collapsed"] = collapsed
    best = {}
    for h in deduped:
        ref = "path:" + h["path"]
        if ref not in best or h["score"] > best[ref]:
            best[ref] = h["score"]
    ranked = sorted(best.items(), key=lambda kv: -kv[1])
    return [r for r, _ in ranked]


def weaviate_cms_docrefs(arm_result):
    """Doc-level dedupe to (collection, key, lang)."""
    best = {}
    for h in arm_result["raw_hits"]:
        ref = f"cms:{h['collection']}|{h['key']}|{h['lang']}"
        if ref not in best or h["score"] > best[ref]:
            best[ref] = h["score"]
    ranked = sorted(best.items(), key=lambda kv: -kv[1])
    return [r for r, _ in ranked]


def build_path_groups():
    """(normalize_title, parent-dir) -> [repo paths] over `git ls-files`.

    Proxy for the Weaviate SSOTDocument corpus (index-ssot.mjs
    DOCUMENT_PATTERNS): docrefs only contain actually-indexed hits, so
    non-corpus paths landing in a group are inert. Computed once per
    run — no live calls (card bench-v2-recurring-event-qrel-staleness,
    option a).
    """
    try:
        out = subprocess.run(
            ["git", "ls-files"], cwd=REPO, capture_output=True,
            text=True, timeout=60, check=True)
    except Exception:
        return {}
    groups = {}
    for p in out.stdout.splitlines():
        if p:
            groups.setdefault(path_group_key(p), []).append(p)
    return groups


def expand_qrel_group(rel_specs, groups):
    """Expand path-like qrels to every corpus path sharing the qrel's
    hit_dedupe group key (normalized title + parent dir) — keep-newest
    dedupe makes a pinned sibling stale, but any sibling is the same
    consumer-visible answer. Returns (expanded_specs, group_sizes).
    """
    expanded = list(rel_specs)
    seen = set(rel_specs)
    group_sizes = {}
    for spec in rel_specs:
        if "|" in spec or "/" not in spec:
            continue
        sibs = groups.get(path_group_key(spec)) or [spec]
        group_sizes[spec] = len(sibs)
        for s in sibs:
            if s not in seen:
                seen.add(s)
                expanded.append(s)
    return expanded, group_sizes


def cross_dir_siblings(ranked_refs, exact_specs, limit=3):
    """Refs sharing a path-qrel's normalized title but in a DIFFERENT
    parent dir — recurring-event relatives that strict (title, dir)
    grouping does not count relevant (e.g. live card vs cards/archive
    spec-gap chain). Diagnostic only; never affects hit@5/MRR.
    """
    qrel_groups = {}
    for s in exact_specs:
        if "|" in s or "/" not in s:
            continue
        nt = normalize_title(s.rsplit("/", 1)[-1])
        if len(nt) >= 4:
            qrel_groups.setdefault(nt, set()).add(path_group_key(s))
    if not qrel_groups:
        return []
    out = []
    for i, r in enumerate(ranked_refs[:10], 1):
        if not r.startswith("path:"):
            continue
        p = r[len("path:"):]
        nt = normalize_title(p.rsplit("/", 1)[-1])
        gk = path_group_key(p)
        if nt in qrel_groups and gk not in qrel_groups[nt]:
            out.append({"rank": i, "ref": r})
            if len(out) >= limit:
                break
    return out


def matches_qrel(ref, subset, rel_specs):
    if subset == "cms":
        for spec in rel_specs:
            if "|" in spec:
                if ref == f"cms:{spec}":
                    return True
            else:
                if ref == f"cms:{spec}" or ref.startswith(f"cms:ada-cms-pages|{spec}|"):
                    return True
        return False
    return ref in {"path:" + k for k in rel_specs}


def score(ranked_refs, subset, rel_specs, exact_specs=None):
    """rel_specs may be group-expanded (recurring-event siblings); pass
    the original pinned specs as exact_specs so match_kind can tell an
    exact qrel hit from a group-sibling hit."""
    seen = []
    for r in ranked_refs:
        if r not in seen:
            seen.append(r)
    top5 = seen[:5]
    exact = exact_specs if exact_specs is not None else rel_specs
    hit5 = any(matches_qrel(r, subset, rel_specs) for r in top5)
    rr = 0.0
    rank = None
    match = None
    match_kind = None
    for i, r in enumerate(seen, 1):
        if matches_qrel(r, subset, rel_specs):
            rr = 1.0 / i
            rank = i
            match = r
            match_kind = ("exact" if matches_qrel(r, subset, exact)
                          else "group")
            break
    return {"hit@5": bool(hit5), "mrr": rr, "rank": rank, "top5": top5,
            "match": match, "match_kind": match_kind,
            "cross_dir_siblings": cross_dir_siblings(seen, exact)}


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
    return {"n": len(hits),
            "recall@5": round(sum(hits) / len(hits), 4) if hits else None,
            "mrr": round(sum(mrrs) / len(mrrs), 4) if mrrs else None,
            "p50_ms": pct(lat, 50), "p95_ms": pct(lat, 95),
            "mean_ms": round(statistics.mean(lat), 1) if lat else None}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--fixture", default=str(FIXTURE))
    ap.add_argument("--subset", default="all",
                    help="all, or a fixture subset name (shared, cms, "
                         "kanban, dispatch, reports, jobs, inbox)")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--no-publish", action="store_true")
    ap.add_argument("--strict-qrels", action="store_true",
                    help="disable group-aware qrel expansion "
                         "(recurring-event siblings count only via the "
                         "pinned path)")
    ap.add_argument("--out", default=str(OUT_JSON))
    ap.add_argument("--out-md", default=str(OUT_MD))
    args = ap.parse_args()

    queries = json.loads(Path(args.fixture).read_text())["queries"]
    if args.subset != "all":
        queries = [q for q in queries if q["subset"] == args.subset]
    if args.limit:
        queries = queries[:args.limit]
    key2ref = load_inventory()
    path_groups = {} if args.strict_qrels else build_path_groups()
    group_aware = {
        "enabled": not args.strict_qrels,
        "rule": "path qrel relevant-set expanded to all git-ls-files "
                "paths sharing hit_dedupe (normalize_title(basename), "
                "parent-dir); match_kind=group marks sibling hits, "
                "cross_dir_siblings lists same-title/different-dir "
                "relatives (diagnostic only)",
        "corpus_paths": sum(len(v) for v in path_groups.values()),
        "groups": len(path_groups),
    }

    rows = []
    for i, q in enumerate(queries):
        row = {"id": q["id"], "subset": q["subset"], "lang": q["lang"],
               "query": q["query"], "relevant": q["relevant"]}
        exact_specs = q["relevant"]
        rel_specs = q["relevant"]
        group_sizes = {}
        if q["subset"] != "cms" and path_groups:
            rel_specs, group_sizes = expand_qrel_group(q["relevant"],
                                                       path_groups)
        if group_sizes:
            row["qrel_group_sizes"] = group_sizes

        if q["subset"] in WEAVIATE_ONLY_SUBSETS:
            row["mddb"] = {"skipped": "corpus not in mddb", "scored": False}
        else:
            colls = MDDB_CMS_COLLECTIONS if q["subset"] == "cms" else MDDB_COLLECTIONS
            m = mddb_arm(q["query"], collections=colls)
            refs = mddb_docrefs(m, key2ref, q["subset"])
            row["mddb"] = {"arm": "mddb-cms" if q["subset"] == "cms" else "mddb",
                           "wall_ms": round(m["wall_ms"], 1),
                           "server_ms_max": m["server_ms_max"],
                           "score": score(refs, q["subset"], rel_specs,
                                          exact_specs),
                           "ranked": refs[:10],
                           "per_collection": m["per_collection"],
                           "scored": True}

        if q["subset"] in MDDB_ONLY_SUBSETS:
            row["weaviate"] = {"skipped": "no corpus", "scored": False}
        elif q["subset"] == "cms":
            try:
                w = weaviate_cms_arm(q["query"])
                wrefs = weaviate_cms_docrefs(w)
                row["weaviate"] = {
                    "arm": "weaviate-cms",
                    "collection": "CMSPage",
                    "wall_ms": round(w["wall_ms"], 1),
                    "embed_ms": round(w["embed_ms"], 1),
                    "query_ms": round(w["query_ms"], 1),
                    "score": score(wrefs, q["subset"], rel_specs,
                                   exact_specs),
                    "ranked": wrefs[:10],
                    "scored": True}
            except Exception as e:
                row["weaviate"] = {"arm": "weaviate-cms", "error": str(e), "scored": False}
        else:
            try:
                w = weaviate_arm(q["query"])
                wrefs = weaviate_docrefs(w)
                row["weaviate"] = {
                    "arm": "weaviate",
                    "collection": "SSOTDocument",
                    "wall_ms": round(w["wall_ms"], 1),
                    "embed_ms": round(w["embed_ms"], 1),
                    "query_ms": round(w["query_ms"], 1),
                    "score": score(wrefs, q["subset"], rel_specs,
                                   exact_specs),
                    "ranked": wrefs[:10],
                    "scored": True}
            except Exception as e:
                row["weaviate"] = {"arm": "weaviate", "error": str(e), "scored": False}

        rows.append(row)
        ms = (row.get("mddb") or {}).get("score") or {}
        ws = (row.get("weaviate") or {}).get("score") or {}
        mk = {"exact": "", "group": "g"}.get(ws.get("match_kind"), "")
        xd = "x" if ws.get("cross_dir_siblings") else ""
        print(f"[{i+1}/{len(queries)}] {q['id']} {q['subset']}/{q['lang']} "
              f"mddb hit={ms.get('hit@5','-')} rank={ms.get('rank','-')} "
              f"{(row.get('mddb') or {}).get('wall_ms','-')}ms | "
              f"wv hit={ws.get('hit@5','-')}{mk} rank={ws.get('rank','-')}{xd} "
              f"{(row.get('weaviate') or {}).get('wall_ms','-')}ms",
              flush=True)

    # ---- aggregate ----
    def group(sub_rows, key):
        out = {}
        for k in sorted({r[key] for r in sub_rows}):
            sub = [r for r in sub_rows if r[key] == k]
            out[k] = {"mddb": summarize(sub, "mddb"),
                      "weaviate": summarize(sub, "weaviate")}
        return out

    cms_rows = [r for r in rows if r["subset"] == "cms"]
    cms_by_lang = group(cms_rows, "lang")
    cms_summary = {
        "mddb": summarize(cms_rows, "mddb"),
        "weaviate_cms": summarize(cms_rows, "weaviate"),
        "by_lang": cms_by_lang,
    }

    result = {
        "card": "weaviate-cms-pages-bench-arm-mddb-export",
        "ran_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "fixture": str(FIXTURE),
        "arms": {
            "mddb": {"url": MDDB,
                     "collections": MDDB_COLLECTIONS,
                     "cms_collections": MDDB_CMS_COLLECTIONS,
                     "topK_per_collection": TOPK_MERGE,
                     "model": "bge-m3 (server-side embed via embed-pool)"},
            "weaviate": {"url": WV, "collection": "SSOTDocument",
                         "alpha": ALPHA, "embed": f"{EMBED} all-MiniLM-L6-v2 384d",
                         "limit": WV_LIMIT},
            "weaviate_cms": {"url": WV, "collection": "CMSPage",
                             "alpha": ALPHA, "embed": f"{EMBED} all-MiniLM-L6-v2 384d",
                             "limit": WV_LIMIT,
                             "dedupe": "(collection,key,lang)"}},
        "n_queries": len(rows),
        "group_aware_qrels": group_aware,
        "overall": {"mddb": summarize(rows, "mddb"),
                    "weaviate": summarize(rows, "weaviate")},
        "by_subset": group(rows, "subset"),
        "by_lang": group(rows, "lang"),
        "cms_summary": cms_summary,
        "rows": rows,
    }
    out_json = Path(args.out)
    out_json.parent.mkdir(parents=True, exist_ok=True)
    out_json.write_text(json.dumps(result, indent=1, ensure_ascii=False))
    print(f"\nwrote {out_json}")

    # ---- markdown report ----
    o = result["overall"]
    sh = result["by_subset"].get("shared") or {
        "mddb": summarize([], "mddb"), "weaviate": summarize([], "weaviate")}
    cm = result["by_subset"].get("cms") or {
        "mddb": summarize([], "mddb"), "weaviate": summarize([], "weaviate")}
    cms_scored = cm["weaviate"]["n"] > 0 and cm["mddb"]["n"] > 0
    wv_beats = (
        cms_scored
        and ((cm["weaviate"]["recall@5"] or 0) > (cm["mddb"]["recall@5"] or 0)
             or ((cm["weaviate"]["recall@5"] or 0) == (cm["mddb"]["recall@5"] or 0)
                 and (cm["weaviate"]["mrr"] or 0) > (cm["mddb"]["mrr"] or 0)))
    )
    verdict_label = (
        "NO VERDICT — cms subset empty (n=0); the a/b decision rule is not evaluable on this fixture"
        if not cms_scored else
        "OPTION (a): weaviate-cms beats mddb-semantic on cms subset — file recurring CMSPage sync job"
        if wv_beats else
        "OPTION (b): weaviate-cms does NOT beat mddb-semantic on cms subset — delete CMSPage, mddb keeps ada-cms-pages"
    )

    md = f"""# Retrieval bench — mddb-semantic vs weaviate-hybrid incl. CMSPage ({result['ran_at']})

Card `weaviate-cms-pages-bench-arm-mddb-export` (decision doc `docs/ssot/jobs/mddb/2026-12-30-weaviate-cms-pages-dual-store-decision.yml`) · fixture
`fixtures/bench-retrieval-mddb-weaviate.json` (n={result['n_queries']} queries) · raw results `{args.out}`.

## Verdict (pre-registered decision rule)

**{verdict_label}**

- CMS subset (`n={cm['mddb']['n']}`):
  - `mddb` (bge-m3 vector-only across 4 `ada-cms-pages*` collections): recall@5={cm['mddb']['recall@5']}, MRR={cm['mddb']['mrr']}, p50={cm['mddb']['p50_ms']}ms, p95={cm['mddb']['p95_ms']}ms
  - `weaviate-cms` (`CMSPage` hybrid alpha={ALPHA}, MiniLM-L6-v2 384d): recall@5={cm['weaviate']['recall@5']}, MRR={cm['weaviate']['mrr']}, p50={cm['weaviate']['p50_ms']}ms, p95={cm['weaviate']['p95_ms']}ms

## Arms

| arm | endpoint | corpus | query path |
|---|---|---|---|
| mddb (shared) | `{MDDB}/v1/vector-search` × {len(MDDB_COLLECTIONS)} collections | ada-cms-pages, infrastructure-ssot, kb-*, chaba-docs | server-side bge-m3 embed + int8 quantized search + oversample=10 |
| mddb (cms) | `{MDDB}/v1/vector-search` × {len(MDDB_CMS_COLLECTIONS)} CMS collections | ada-cms-pages, -kk, -kk-dev, -mn | server-side bge-m3 embed + doc dedupe `(collection,key,lang)` |
| weaviate (shared) | `{WV}/v1/graphql` hybrid alpha={ALPHA} on `SSOTDocument` | expanded KNB-3664 repo docs | `{EMBED}/embed-single` (all-MiniLM-L6-v2 384d) + BM25+vector |
| weaviate-cms | `{WV}/v1/graphql` hybrid alpha={ALPHA} on `CMSPage` | all 4 `ada-cms-pages*` collections (2,307 docs) | `{EMBED}/embed-single` (all-MiniLM-L6-v2 384d) + BM25+vector + dedupe `(collection,key,lang)` |

## CMS subset (`n={cm['mddb']['n']}`: 12 original + 6 kk/mn)

| arm | n | recall@5 | MRR | p50 ms | p95 ms | mean ms |
|---|---|---|---|---|---|---|
| mddb-cms | {cm['mddb']['n']} | {cm['mddb']['recall@5']} | {cm['mddb']['mrr']} | {cm['mddb']['p50_ms']} | {cm['mddb']['p95_ms']} | {cm['mddb']['mean_ms']} |
| weaviate-cms | {cm['weaviate']['n']} | {cm['weaviate']['recall@5']} | {cm['weaviate']['mrr']} | {cm['weaviate']['p50_ms']} | {cm['weaviate']['p95_ms']} | {cm['weaviate']['mean_ms']} |

### CMS subset by language

| lang | arm | n | recall@5 | MRR | p50 ms | p95 ms |
|---|---|---|---|---|---|---|
"""
    for lang, g in cms_by_lang.items():
        for arm in ("mddb", "weaviate"):
            s = g[arm]
            arm_label = "mddb-cms" if arm == "mddb" else "weaviate-cms"
            md += (f"| {lang} | {arm_label} | {s['n']} | {s['recall@5']} | "
                   f"{s['mrr']} | {s['p50_ms']} | {s['p95_ms']} |\n")

    md += f"""
## Shared corpus (`n={sh['mddb']['n']}`)

| arm | n | recall@5 | MRR | p50 ms | p95 ms |
|---|---|---|---|---|---|
| mddb | {sh['mddb']['n']} | {sh['mddb']['recall@5']} | {sh['mddb']['mrr']} | {sh['mddb']['p50_ms']} | {sh['mddb']['p95_ms']} |
| weaviate | {sh['weaviate']['n']} | {sh['weaviate']['recall@5']} | {sh['weaviate']['mrr']} | {sh['weaviate']['p50_ms']} | {sh['weaviate']['p95_ms']} |

## Overall — all scored queries (`n={result['n_queries']}`)

| arm | n | recall@5 | MRR | p50 ms | p95 ms | mean ms |
|---|---|---|---|---|---|---|
| mddb | {o['mddb']['n']} | {o['mddb']['recall@5']} | {o['mddb']['mrr']} | {o['mddb']['p50_ms']} | {o['mddb']['p95_ms']} | {o['mddb']['mean_ms']} |
| weaviate | {o['weaviate']['n']} | {o['weaviate']['recall@5']} | {o['weaviate']['mrr']} | {o['weaviate']['p50_ms']} | {o['weaviate']['p95_ms']} | {o['weaviate']['mean_ms']} |

## Overall by language

| lang | arm | n | recall@5 | MRR | p50 ms | p95 ms |
|---|---|---|---|---|---|---|
"""
    for lang, g in result["by_lang"].items():
        for arm in ("mddb", "weaviate"):
            s = g[arm]
            md += (f"| {lang} | {arm} | {s['n']} | {s['recall@5']} | "
                   f"{s['mrr']} | {s['p50_ms']} | {s['p95_ms']} |\n")

    md += """
## Per-query CMS detail

| id | lang | query | mddb hit@5 (rank) | weaviate-cms hit@5 (rank) |
|---|---|---|---|---|
"""
    for r in cms_rows:
        ms = r["mddb"].get("score") or {}
        ws = r["weaviate"].get("score") or {}
        qtxt = r["query"].replace("|", "\\|")[:55]
        md += (f"| {r['id']} | {r['lang']} | {qtxt} | "
               f"{ms.get('hit@5','-')} ({ms.get('rank','-')}) | "
               f"{ws.get('hit@5','-')} ({ws.get('rank','-')}) |\n")

    # Recurring-event group-aware qrel reporting (card
    # bench-v2-recurring-event-qrel-staleness): which queries matched
    # via a same-group sibling vs the pinned path, and which misses had
    # same-title/different-dir relatives in the top ranks.
    grp_rows = []
    for r in rows:
        for arm in ("mddb", "weaviate"):
            a = r.get(arm) or {}
            s = a.get("score") or {}
            if not a.get("scored"):
                continue
            if s.get("match_kind") == "group" or s.get("cross_dir_siblings"):
                grp_rows.append((r["id"], arm, s))
    if grp_rows:
        md += """
## Recurring-event group qrels

Path qrels are expanded to every corpus path sharing the pinned doc's
`hit_dedupe` group key — (normalize_title(basename), parent dir) — so a
hit on ANY sibling of a recurring event counts relevant, mirroring the
keep-newest collapse consumers see. `match_kind=group` = matched a
sibling, not the pinned path; `cross_dir_siblings` = same normalized
title in a different parent dir (NOT counted relevant — diagnostic).

| id | arm | hit@5 | rank | match_kind | match | cross-dir siblings |
|---|---|---|---|---|---|---|
"""
        for qid, arm, s in grp_rows:
            xds = "; ".join(f"#{x['rank']} {x['ref']}"
                            for x in (s.get("cross_dir_siblings") or []))
            md += (f"| {qid} | {arm} | {s.get('hit@5')} | {s.get('rank')} | "
                   f"{s.get('match_kind')} | {s.get('match') or '-'} | "
                   f"{xds or '-'} |\n")

    out_md = Path(args.out_md)
    out_md.parent.mkdir(parents=True, exist_ok=True)
    out_md.write_text(md)
    print(f"wrote {out_md}")

    if not args.no_publish:
        publish(result, out_md, out_json)


def publish(result, out_md, out_json):
    now = datetime.datetime.now().astimezone()
    ts = now.strftime("%Y%m%d-%H%M%S")
    o = result["overall"]
    sh = result["by_subset"].get("shared") or {
        "mddb": summarize([], "mddb"), "weaviate": summarize([], "weaviate")}
    cm = result["by_subset"].get("cms") or {
        "mddb": summarize([], "mddb"), "weaviate": summarize([], "weaviate")}
    payload = {
        "card": result["card"], "n_queries": result["n_queries"],
        "mddb": o["mddb"], "weaviate": o["weaviate"],
        "shared_mddb": sh["mddb"], "shared_weaviate": sh["weaviate"],
        "cms_mddb": cm["mddb"], "cms_weaviate": cm["weaviate"],
        "cms_by_lang": result["cms_summary"]["by_lang"],
        "by_lang": result["by_lang"], "ran_at": result["ran_at"],
        "report": str(out_md), "raw": str(out_json)}
    md = f"""# Retrieval bench — mddb vs weaviate CMSPage ({now:%Y-%m-%d %H:%M})

kind:benchmark · suite `retrieval-bench` · card
`weaviate-cms-pages-bench-arm-mddb-export` · n={result['n_queries']}
queries (50 shared-corpus + 18 ada-cms-pages*, known-item qrels, EN/TH mix).

## CMS subset (n={cm['mddb']['n']})

| arm | recall@5 | MRR | p50 | p95 |
|---|---|---|---|---|
| mddb-cms :11027 ×4 CMS collections | {cm['mddb']['recall@5']} | {cm['mddb']['mrr']} | {cm['mddb']['p50_ms']}ms | {cm['mddb']['p95_ms']}ms |
| weaviate-cms :8084 hybrid alpha=0.5 CMSPage | {cm['weaviate']['recall@5']} | {cm['weaviate']['mrr']} | {cm['weaviate']['p50_ms']}ms | {cm['weaviate']['p95_ms']}ms |

Full report: `{out_md}` · raw: `{out_json}` · fixture:
`fixtures/bench-retrieval-mddb-weaviate.json` · runner:
`scripts/bench-retrieval-mddb-weaviate.py`.

```json
{json.dumps(payload, indent=2, ensure_ascii=False)}
```
"""
    key = f"bench/retrieval-cms-pages-{ts}"
    post(f"{MDDB_OPS}/v1/add", {
        "collection": "ada-ha-scenario-reports", "key": key, "lang": "en",
        "contentMd": md,
        "meta": {"kind": ["benchmark"], "suite": ["retrieval-bench"],
                 "engine": ["mddb-vs-weaviate-cms"],
                 "card": [result["card"]],
                 "score": [f"{(cm['mddb']['recall@5'] or 0):.4f}"],
                 "champ_score": [f"{(cm['weaviate']['recall@5'] or 0):.4f}"],
                 "p50_ms": [str(cm["mddb"]["p50_ms"])],
                 "p95_ms": [str(cm["mddb"]["p95_ms"])],
                 "ts": [now.isoformat(timespec="seconds")]}})
    print(f"[publish] {key} -> {MDDB_OPS}/v1/add")


if __name__ == "__main__":
    main()
