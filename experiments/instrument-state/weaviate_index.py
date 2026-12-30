#!/usr/bin/env python3
"""instrument-state — Weaviate analogy index (MEM-3705).

Embeds each matched impulse (event signature + dims + raw event) into
the Weaviate `InstrumentImpulse` collection so queries like "what
rhymed with this impulse mix" retrieve historically similar episodes.

- vectorizer: none — vectors come from the Gemini embed proxy
  (EMBED_PROXY_URL, default http://127.0.0.1:11435/api/embed,
  gemini-embedding-2 / 768d — same space as SSOTDocument indexing)
- Weaviate: WEAVIATE_URL (default http://100.123.163.11:8084)
- idempotent: object uuid = uuid5(impulse type + valid_at + source)
- each object carries xau_fwd_20d (forward XAU return observed after
  the impulse) so retrieval answers "what happened next" when history
  exists; null for recent events.

Usage:
  weaviate_index.py --index [--since YYYY-MM-DD]
  weaviate_index.py --query "fomc hike gold" [--limit 5]
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.request
import uuid
from datetime import date, timedelta
from pathlib import Path

import pandas as pd
import yaml

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import state as S  # noqa: E402

WEAVIATE = os.environ.get(
    "WEAVIATE_URL", "http://100.123.163.11:8084").rstrip("/")
EMBED = os.environ.get(
    "EMBED_PROXY_URL", "http://127.0.0.1:11435").rstrip("/")
CLASS = "InstrumentImpulse"
NS = uuid.UUID("6f1d2c3e-4a5b-4c6d-8e9f-0a1b2c3d4e5f")  # instrument-state

PROPS = [
    ("impulseType", "text"), ("source", "text"), ("validAt", "text"),
    ("instrument", "text"), ("dims", "text"), ("content", "text"),
    ("magnitude", "number"), ("confidence", "text"),
    ("halflifeDays", "number"), ("xauFwd20d", "number"),
]


def http(url, payload=None, method=None):
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(
        url, data=data, method=method,
        headers={"Content-Type": "application/json"})
    return json.loads(urllib.request.urlopen(req, timeout=60).read())


def embed(texts):
    r = http(EMBED + "/api/embed",
             {"model": "text-embedding-004", "input": texts})
    return r["embeddings"]


def ensure_class():
    try:
        http(f"{WEAVIATE}/v1/schema/{CLASS}")
        return
    except Exception:
        pass
    body = {
        "class": CLASS,
        "description": "instrument-state impulse episodes for analogy "
                       "retrieval (OPS-3666/MEM-3705)",
        "vectorizer": "none",
        "vectorIndexConfig": {"distance": "cosine"},
        "properties": [
            {"name": n, "dataType": [t],
             "description": d} for (n, t), d in
            zip(PROPS, [
                "signature name", "raw event ref", "event date",
                "instrument", "dim deltas applied", "embedded text",
                "signature magnitude", "confidence band",
                "decay halflife days", "XAU fwd 20d return"])],
    }
    http(f"{WEAVIATE}/v1/schema", body)
    print(f"created class {CLASS}")


def impulse_text(imp):
    dims = ", ".join(f"{k}{v:+.2f}" for k, v in
                     sorted((imp.get("dims") or {}).items()))
    return (f"{imp['type']} event on {imp.get('instrument','gold')} "
            f"({imp.get('valid_at','?')}): pushes {dims}; "
            f"confidence {imp.get('confidence','?')}, "
            f"halflife {imp.get('halflife_days','?')}d; "
            f"source {imp.get('raw') or imp.get('source','?')}")


def xau_fwd20(valid_at: str):
    """Forward 20-trading-day XAU return after the impulse date."""
    try:
        xau = pd.read_csv(S.DATA / "xau_usd.csv",
                          parse_dates=["date"]).set_index("date")["close"]
        xau = xau[~xau.index.duplicated()].sort_index()
        d = pd.Timestamp(valid_at)
        fut = xau[xau.index > d]
        past = xau[xau.index <= d]
        if len(fut) < 20 or not len(past):
            return None
        return round(float(fut.iloc[19] / past.iloc[-1] - 1), 4)
    except Exception:
        return None


def _iter_events(since):
    import re
    sigs = yaml.safe_load((HERE / "impulses.yaml").read_text())["signatures"]
    events = []
    for f in sorted(S.EVENT_STORE.glob("*.jsonl")):
        for line in f.read_text().splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                ev = json.loads(line)
            except json.JSONDecodeError:
                continue
            events.append((f.stem, ev))
    cat = Path(os.environ.get(
        "INSTRUMENT_CATALOG", S.REPO / "experiments"))
    if cat.is_dir():
        for ev in S.load_catalog_events(cat, since):
            events.append((ev["class"], ev))
    for cls, ev in events:
        ad = ev.get("ann_date") or ev.get("date")
        try:
            evd = date.fromisoformat(str(ad)[:10])
        except (TypeError, ValueError):
            continue
        if evd < since:
            continue
        sub = str(ev.get("subtype") or ev.get("type") or "")
        direc = str(ev.get("direction") or "").lower()
        for name, sig in sigs.items():
            m = sig.get("match")
            if not m or m.get("class") != cls:
                continue
            if m.get("subtype") and not re.search(m["subtype"], sub, re.I):
                continue
            if m.get("direction") and direc != m["direction"].lower():
                continue
            events_out = {
                "type": name, "dims": sig.get("dims") or {},
                "magnitude": sig.get("magnitude", 1.0),
                "confidence": sig.get("confidence", "medium"),
                "halflife_days": sig.get("halflife_days", 14),
                "valid_at": evd.isoformat(),
                "raw": f"{cls}/{sub or ev.get('entity') or ev.get('id','?')}",
                "source": cls,
            }
            yield events_out
            break


def obj_uuid(imp):
    return str(uuid.uuid5(NS, f"{imp['type']}|{imp['valid_at']}|"
                               f"{imp['raw']}"))


def index(since: date):
    ensure_class()
    imps = list(_iter_events(since))
    imps_cfg = yaml.safe_load((HERE / "impulses.yaml").read_text())
    imps += S.derive_impulses(imps_cfg.get("derived"), date.today(), since)
    print(f"{len(imps)} impulses since {since}")
    # dedupe identical signature events (same type+date+raw)
    seen = {}
    for imp in imps:
        seen[obj_uuid(imp)] = imp
    imps = list(seen.values())
    print(f"{len(imps)} unique after dedupe")

    texts = [impulse_text(i) for i in imps]
    vecs = []
    B = 16
    for i in range(0, len(texts), B):
        vecs.extend(embed(texts[i:i + B]))
        print(f"  embedded {min(i + B, len(texts))}/{len(texts)}")

    objs = []
    for imp, vec, text in zip(imps, vecs, texts):
        dims = "; ".join(f"{k}{v:+.2f}" for k, v in
                         sorted((imp.get("dims") or {}).items()))
        props = {
            "impulseType": imp["type"], "source": imp.get("source", ""),
            "validAt": imp["valid_at"], "instrument": "goldTHB",
            "dims": dims, "content": text,
            "magnitude": imp.get("magnitude", 1.0),
            "confidence": imp.get("confidence", "medium"),
            "halflifeDays": imp.get("halflife_days", 14),
            "xauFwd20d": xau_fwd20(imp["valid_at"]),
        }
        objs.append({"class": CLASS, "id": obj_uuid(imp),
                     "vector": vec, "properties": props})
    # weaviate batch upsert
    for i in range(0, len(objs), 50):
        batch = objs[i:i + 50]
        http(f"{WEAVIATE}/v1/batch/objects",
             {"objects": [{"class": o["class"], "id": o["id"],
                           "vector": o["vector"],
                           "properties": o["properties"]}
                          for o in batch]})
    print(f"upserted {len(objs)} objects into {CLASS}")


def query(q: str, limit: int):
    ensure_class()
    vec = embed([q])[0]
    r = http(f"{WEAVIATE}/v1/graphql",
             {"query": f"""{{ Get {{ {CLASS}(
                nearVector: {{vector: {json.dumps(vec)}}},
                limit: {limit}) {{
                impulseType validAt source dims confidence
                halflifeDays xauFwd20d content _additional {{id}}
            }} }} }}"""})
    res = r.get("data", {}).get("Get", {}).get(CLASS, [])
    for o in res:
        print(f"- [{o.get('_additional',{}).get('id','?')[:8]}] "
              f"{o.get('validAt')} {o.get('impulseType')} "
              f"conf={o.get('confidence')} fwd20={o.get('xauFwd20d')}")
        print(f"    {o.get('content','')[:160]}")
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--index", action="store_true")
    ap.add_argument("--query")
    ap.add_argument("--limit", type=int, default=5)
    ap.add_argument("--since", default="2021-01-01")
    args = ap.parse_args()
    if args.index:
        index(date.fromisoformat(args.since))
    if args.query:
        query(args.query, args.limit)
    if not (args.index or args.query):
        ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
