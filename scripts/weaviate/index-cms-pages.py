#!/usr/bin/env python3
"""Export ada-cms-pages* from MDDB :11027 and ingest into Weaviate CMSPage.

Uses Chonkie SentenceChunker (512 tokens, 50 overlap — matching
scripts/chunk-text.py), embeds via MiniLM (:5000/embed or /embed-single),
and upserts with deterministic UUID per (collection|key|lang|chunkIndex)
so re-runs are idempotent.

Run with /home/tony/venv-embeddings/bin/python for chonkie, or falls back
to invoking scripts/chunk-text.py via that venv if run under system python.
"""
import argparse
import datetime
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent.parent
SCHEMA_PATH = Path(__file__).resolve().parent / "cms-schema.json"
DEFAULT_EXPORT = REPO / "data" / "cms-pages-export.jsonl"
DEFAULT_STATE = REPO / "data" / "cms-pages-ingest-state.json"

MDDB_URL = os.environ.get("MDDB_CMS_URL", "http://100.102.134.91:11027").rstrip("/")
WEAVIATE_URL = os.environ.get("WEAVIATE_URL", "http://100.123.163.11:8084").rstrip("/")
EMBED_URL = os.environ.get("EMBED_URL", "http://100.123.163.11:5000").rstrip("/")
COLLECTIONS = [
    "ada-cms-pages",
    "ada-cms-pages-kk",
    "ada-cms-pages-kk-dev",
    "ada-cms-pages-mn",
]
CLASS_NAME = "CMSPage"


def http_json(url, payload=None, method=None, timeout=90, retries=3):
    data = json.dumps(payload).encode() if payload is not None else None
    headers = {"Content-Type": "application/json"} if data is not None else {}
    m = method or ("POST" if data is not None else "GET")
    last_err = None
    for i in range(retries):
        try:
            req = urllib.request.Request(url, data=data, headers=headers, method=m)
            with urllib.request.urlopen(req, timeout=timeout) as r:
                raw = r.read()
                return r.status, (json.loads(raw) if raw else None)
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", errors="replace")
            if e.code < 500 and e.code != 429:
                return e.code, body
            last_err = RuntimeError(f"HTTP {e.code} on {m} {url}: {body[:200]}")
        except Exception as e:
            last_err = e
        if i < retries - 1:
            time.sleep(2 * (i + 1))
    raise last_err


def export_mddb(out_path: Path):
    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = out_path.with_suffix(".jsonl.tmp")
    total = 0
    counts = {}
    with tmp_path.open("w", encoding="utf-8") as f:
        for col in COLLECTIONS:
            offset = 0
            col_count = 0
            while True:
                status, page = http_json(
                    f"{MDDB_URL}/v1/search",
                    {"collection": col, "limit": 500, "offset": offset},
                    timeout=60,
                )
                if status != 200 or not isinstance(page, list):
                    raise RuntimeError(f"MDDB search failed for {col}@{offset}: {status} {page}")
                if not page:
                    break
                for doc in page:
                    doc["collection"] = col
                    f.write(json.dumps(doc, ensure_ascii=False) + "\n")
                    col_count += 1
                    total += 1
                if len(page) < 500:
                    break
                offset += 500
            counts[col] = col_count
            print(f"[export] {col}: {col_count} docs", flush=True)
    tmp_path.replace(out_path)
    print(f"[export] TOTAL {total} docs -> {out_path}", flush=True)
    return counts


def ensure_class(recreate=False):
    status, _ = http_json(f"{WEAVIATE_URL}/v1/schema/{CLASS_NAME}")
    if status == 200:
        if not recreate:
            print(f"[schema] {CLASS_NAME} exists — keeping (idempotent upsert)", flush=True)
            return
        d_status, d_body = http_json(f"{WEAVIATE_URL}/v1/schema/{CLASS_NAME}", method="DELETE")
        if d_status not in (200, 204):
            raise RuntimeError(f"Failed deleting {CLASS_NAME}: {d_status} {d_body}")
        print(f"[schema] deleted {CLASS_NAME}", flush=True)
    schema = json.loads(SCHEMA_PATH.read_text())
    c_status, c_body = http_json(f"{WEAVIATE_URL}/v1/schema", payload=schema, method="POST")
    if c_status not in (200, 201):
        raise RuntimeError(f"Failed creating {CLASS_NAME}: {c_status} {c_body}")
    print(f"[schema] created {CLASS_NAME}", flush=True)


def chunk_uuid(collection: str, key: str, lang: str, chunk_index: int) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"{CLASS_NAME}|{collection}|{key}|{lang}|{chunk_index}"))


def first_str(val, default=""):
    if isinstance(val, list):
        return str(val[0]) if val else default
    return str(val) if val is not None else default


def parse_rfc3339(doc: dict) -> str:
    meta = doc.get("meta") or {}
    candidates = [
        first_str(meta.get("updated")),
        first_str(meta.get("last_verified")),
        doc.get("updatedAt"),
        doc.get("addedAt"),
    ]
    for raw in candidates:
        if not raw:
            continue
        s = str(raw).strip()
        # Handle Unix epoch ints/strings if present
        if re.fullmatch(r"\d{10}", s):
            return datetime.datetime.fromtimestamp(int(s), tz=datetime.timezone.utc).isoformat()
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", s):
            return f"{s}T00:00:00Z"
        s_norm = s.replace(" ", "T")
        if s_norm.endswith("Z"):
            try:
                datetime.datetime.fromisoformat(s_norm[:-1] + "+00:00")
                return s_norm
            except ValueError:
                pass
        try:
            dt = datetime.datetime.fromisoformat(s_norm)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=datetime.timezone.utc)
            return dt.isoformat()
        except ValueError:
            m = re.match(r"(\d{4}-\d{2}-\d{2})", s)
            if m:
                return f"{m.group(1)}T00:00:00Z"
    return "1970-01-01T00:00:00Z"


def build_chunker(chunk_size=512, chunk_overlap=50):
    try:
        from chonkie import SentenceChunker
        chunker = SentenceChunker(chunk_size=chunk_size, chunk_overlap=chunk_overlap)
        return lambda text: [c.text for c in chunker.chunk(text)] if text.strip() else []
    except ImportError:
        venv_py = "/home/tony/venv-embeddings/bin/python"
        raise RuntimeError(f"chonkie not importable — run with {venv_py}")


def build_local_embedder():
    from sentence_transformers import SentenceTransformer
    model = SentenceTransformer("all-MiniLM-L6-v2", device="cpu")
    print("[embed] loaded local all-MiniLM-L6-v2 (cpu, normalized)", flush=True)
    return lambda texts: model.encode(texts, batch_size=64, normalize_embeddings=True).tolist()


def embed_texts(texts, use_single=False, local_embedder=None):
    if local_embedder is not None:
        return local_embedder(texts)
    if use_single:
        vecs = []
        for t in texts:
            st, data = http_json(f"{EMBED_URL}/embed-single", {"text": t}, timeout=120)
            if st != 200 or not isinstance(data, dict) or not data.get("embedding"):
                raise RuntimeError(f"embed-single failed: {st} {data}")
            vecs.append(data["embedding"])
        return vecs
    st, data = http_json(f"{EMBED_URL}/embed", {"texts": texts}, timeout=180)
    if st != 200 or not isinstance(data, dict) or len(data.get("embeddings") or []) != len(texts):
        raise RuntimeError(f"embed failed: {st} {str(data)[:200]}")
    return data["embeddings"]


def upsert_batch(objects):
    st, data = http_json(f"{WEAVIATE_URL}/v1/batch/objects", {"objects": objects}, timeout=120)
    if st != 200:
        raise RuntimeError(f"batch/objects failed: {st} {str(data)[:300]}")
    errs = []
    for item in data or []:
        res = item.get("result") or {}
        if res.get("errors"):
            errs.append(res["errors"])
    if errs:
        raise RuntimeError(f"batch/objects item errors ({len(errs)}): {errs[0]}")


def fetch_existing_doc_chunks() -> dict:
    """Query Weaviate CMSPage for already-indexed (path -> count of chunks)."""
    counts = {}
    offset = 0
    limit = 2000
    while True:
        q = f"{{ Get {{ {CLASS_NAME}(limit: {limit}, offset: {offset}) {{ path chunkIndex }} }} }}"
        st, data = http_json(f"{WEAVIATE_URL}/v1/graphql", {"query": q}, timeout=60)
        if st != 200 or not isinstance(data, dict):
            raise RuntimeError(f"Failed querying existing {CLASS_NAME}: {st} {data}")
        objs = ((data.get("data") or {}).get("Get") or {}).get(CLASS_NAME) or []
        if not objs:
            break
        for o in objs:
            p = o.get("path")
            if p:
                counts[p] = counts.get(p, 0) + 1
        if len(objs) < limit:
            break
        offset += len(objs)
    return counts


def weaviate_count():
    st, data = http_json(
        f"{WEAVIATE_URL}/v1/graphql",
        {"query": f"{{ Aggregate {{ {CLASS_NAME} {{ meta {{ count }} }} }} }}"},
        timeout=30,
    )
    if st == 200 and isinstance(data, dict):
        return data.get("data", {}).get("Aggregate", {}).get(CLASS_NAME, [{}])[0].get("meta", {}).get("count")
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--export-only", action="store_true")
    ap.add_argument("--refresh-export", action="store_true")
    ap.add_argument("--recreate", action="store_true")
    ap.add_argument("--export-path", default=str(DEFAULT_EXPORT))
    ap.add_argument("--state-path", default=str(DEFAULT_STATE))
    ap.add_argument("--batch-size", type=int, default=64)
    ap.add_argument("--single-embed", action="store_true")
    ap.add_argument("--local-embed", action="store_true", help="run all-MiniLM-L6-v2 locally (equiv to :5000, ~10x faster for bulk ingest)")
    ap.add_argument("--limit-docs", type=int, default=0)
    ap.add_argument("--doc-slice", default="", help="optional START:END doc index slice")
    ap.add_argument("--resume", action="store_true", help="skip docs already recorded in state file")
    ap.add_argument("--resume-from-weaviate", action="store_true", help="skip docs whose full chunk count is already in Weaviate")
    args = ap.parse_args()

    export_path = Path(args.export_path)
    if args.refresh_export or not export_path.exists():
        export_mddb(export_path)
    if args.export_only:
        return

    ensure_class(recreate=args.recreate)
    chunk_fn = build_chunker(512, 50)
    local_embedder = build_local_embedder() if args.local_embed else None
    existing_counts = fetch_existing_doc_chunks() if (args.resume_from_weaviate and not args.recreate) else {}
    if existing_counts:
        print(f"[resume] found {len(existing_counts)} docs already in {CLASS_NAME}", flush=True)

    docs = [json.loads(line) for line in export_path.open(encoding="utf-8") if line.strip()]
    if args.doc_slice:
        s_str, e_str = args.doc_slice.split(":", 1)
        s_idx = int(s_str) if s_str else 0
        e_idx = int(e_str) if e_str else len(docs)
        docs = docs[s_idx:e_idx]
    if args.limit_docs:
        docs = docs[: args.limit_docs]

    state_path = Path(args.state_path)
    state = {}
    if args.resume and not args.recreate and state_path.exists():
        state = json.loads(state_path.read_text())

    t0 = time.time()
    pending_chunks = []  # list of (weaviate_obj_without_vector, text, doc_id, chunk_count)
    docs_done = 0
    chunks_done = 0
    skipped = 0

    def flush():
        nonlocal chunks_done
        if not pending_chunks:
            return
        texts = [c["text"] for c in pending_chunks]
        vecs = embed_texts(texts, use_single=args.single_embed, local_embedder=local_embedder)
        objs = []
        for c, v in zip(pending_chunks, vecs):
            obj = dict(c["obj"])
            obj["vector"] = v
            objs.append(obj)
        upsert_batch(objs)
        chunks_done += len(objs)
        for c in pending_chunks:
            if c["is_last"]:
                state[c["doc_id"]] = {
                    "revision": c["revision"],
                    "chunks": c["total_chunks"],
                }
        pending_chunks.clear()

    for idx, doc in enumerate(docs, 1):
        col = doc["collection"]
        key = doc["key"]
        lang = doc.get("lang") or "en"
        doc_id = f"{col}|{key}|{lang}"
        rev = doc.get("revision") or doc.get("updatedAt") or ""
        if args.resume and doc_id in state and state[doc_id].get("revision") == rev:
            skipped += 1
            continue

        body = doc.get("contentMd") or ""
        chunks = chunk_fn(body)
        if not chunks:
            chunks = [body or key]
        if existing_counts and existing_counts.get(doc_id, 0) >= len(chunks):
            skipped += 1
            continue
        meta = doc.get("meta") or {}
        title = first_str(meta.get("title"), key)
        bank = first_str(meta.get("bank"), col)
        status = first_str(meta.get("status"), "")
        kind = first_str(meta.get("kind"), "page")
        updated = parse_rfc3339(doc)

        total_c = len(chunks)
        for ci, ctext in enumerate(chunks):
            uid = chunk_uuid(col, key, lang, ci)
            obj = {
                "class": CLASS_NAME,
                "id": uid,
                "properties": {
                    "title": title,
                    "content": ctext,
                    "path": doc_id,
                    "key": key,
                    "collection": col,
                    "bank": bank,
                    "lang": lang,
                    "status": status,
                    "kind": kind,
                    "updated": updated,
                    "chunkIndex": ci,
                    "totalChunks": total_c,
                },
            }
            pending_chunks.append({
                "obj": obj,
                "text": ctext,
                "doc_id": doc_id,
                "revision": rev,
                "total_chunks": total_c,
                "is_last": (ci == total_c - 1),
            })
            if len(pending_chunks) >= args.batch_size:
                flush()
        docs_done += 1
        if docs_done % 100 == 0:
            state_path.parent.mkdir(parents=True, exist_ok=True)
            state_path.write_text(json.dumps(state))
            dt = time.time() - t0
            print(
                f"[ingest] {idx}/{len(docs)} docs ({docs_done} indexed, {skipped} skipped), "
                f"{chunks_done} chunks in {dt:.1f}s ({chunks_done/max(dt,0.1):.1f} chunks/s)",
                flush=True,
            )

    flush()
    state_path.parent.mkdir(parents=True, exist_ok=True)
    state_path.write_text(json.dumps(state))
    dt = time.time() - t0
    wv_n = weaviate_count()
    print(
        f"[done] {docs_done} docs ({skipped} skipped), {chunks_done} chunks upserted in {dt:.1f}s; "
        f"Weaviate {CLASS_NAME} count={wv_n}",
        flush=True,
    )


if __name__ == "__main__":
    main()
