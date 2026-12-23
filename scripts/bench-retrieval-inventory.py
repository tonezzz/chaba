#!/usr/bin/env python3
"""Dump Weaviate SSOTDocument + MDDB :11027 collection inventories for the
retrieval bench (card retrieval-bench-mddb-semantic-vs-weaviat-896911).

Outputs (data/bench-retrieval/, gitignored):
  weaviate-docs.json   {rel_path: {title,type,category,language,nchunks}}
  mddb-docs.json       {collection: {key: {rel_path,title,lang,nlangs}}}
"""
import json
import time
import urllib.request
from pathlib import Path

WV = "http://100.123.163.11:8084"
MDDB = "http://100.102.134.91:11027"
REPO_PREFIX = "/home/tony/CascadeProjects/chaba/"
OUT = Path("data/bench-retrieval")
OUT.mkdir(parents=True, exist_ok=True)

COLLECTIONS = [
    "infrastructure-ssot", "kb-development", "kb-features", "kb-operations",
    "kb-system", "chaba-docs", "ada-cms-pages",
]


def post(url, payload, timeout=60):
    req = urllib.request.Request(
        url, data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


def weaviate_inventory():
    docs = {}
    offset = 0
    limit = 1000
    while True:
        q = ("{ Get { SSOTDocument(limit: %d, offset: %d) { path title type "
             "category language chunkIndex } } }" % (limit, offset))
        d = post(f"{WV}/v1/graphql", {"query": q}, timeout=120)
        objs = (d.get("data") or {}).get("Get", {}).get("SSOTDocument") or []
        if not objs:
            break
        for o in objs:
            p = o.get("path") or ""
            rel = p[len(REPO_PREFIX):] if p.startswith(REPO_PREFIX) else p
            e = docs.setdefault(rel, {
                "title": o.get("title"), "type": o.get("type"),
                "category": o.get("category"), "language": o.get("language"),
                "nchunks": 0})
            e["nchunks"] += 1
        offset += len(objs)
        if len(objs) < limit:
            break
        time.sleep(0.05)
    return docs


def norm_mddb_path(coll, meta):
    rel = None
    for k in ("rel_path", "original_path"):
        v = (meta or {}).get(k)
        if v:
            rel = str(v[0] if isinstance(v, list) else v)
            break
    if not rel:
        return None
    if coll == "infrastructure-ssot":
        return "docs/ssot/" + rel
    if coll.startswith("kb-"):
        return rel if rel.startswith("docs/") else "docs/" + rel
    if coll == "chaba-docs":
        return rel if rel.startswith("docs/") else "docs/" + rel
    return rel  # ada-cms-pages etc — no repo path


def mddb_inventory(coll):
    docs = {}
    skip = 0
    while True:
        d = post(f"{MDDB}/v1/search",
                 {"collection": coll, "query": "", "limit": 100,
                  "offset": skip}, timeout=60)
        if not isinstance(d, list) or not d:
            break
        for doc in d:
            meta = doc.get("meta") or {}
            title = ""
            tv = meta.get("title")
            if tv:
                title = str(tv[0] if isinstance(tv, list) else tv)
            lang = doc.get("lang") or "en"
            key = doc.get("key")
            rp = norm_mddb_path(coll, meta)
            slot = docs.setdefault(key, {"langs": set(), "rel_path": rp,
                                         "title": title, "collection": coll})
            slot["langs"].add(lang)
        if len(d) < 100:
            break
        skip += 100
        time.sleep(0.05)
    for v in docs.values():
        v["langs"] = sorted(v["langs"])
        v["nlangs"] = len(v["langs"])
    return docs


def main():
    wv = weaviate_inventory()
    print(f"weaviate docs: {len(wv)}")
    (OUT / "weaviate-docs.json").write_text(json.dumps(wv, indent=1))

    mddb = {}
    for coll in COLLECTIONS:
        t = time.time()
        docs = mddb_inventory(coll)
        mddb[coll] = docs
        print(f"{coll}: {len(docs)} docs ({time.time()-t:.1f}s)")
    (OUT / "mddb-docs.json").write_text(json.dumps(mddb, indent=1))

    # intersection report
    wv_paths = set(wv)
    inter = {}
    for coll, docs in mddb.items():
        if coll == "ada-cms-pages":
            continue
        for key, d in docs.items():
            rp = d.get("rel_path")
            if rp and rp in wv_paths:
                inter.setdefault(rp, {"weaviate": wv[rp], "mddb": {}})
                inter[rp]["mddb"][coll] = {"key": key, "title": d["title"],
                                           "langs": d["langs"]}
    print(f"intersecting repo paths: {len(inter)}")
    (OUT / "intersection.json").write_text(json.dumps(inter, indent=1))
    import collections
    print(collections.Counter(
        p.split("/")[1] if "/" in p else p for p in inter))


if __name__ == "__main__":
    main()
