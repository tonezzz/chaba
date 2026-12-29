#!/usr/bin/env python3
"""Ingest BenchNest sidecar records into MDDB (/v1/add). 

Usage:
  python3 scripts/benchnest-ingest-mddb.py --dry-run /tmp/bench-kanban-triage-*.mddb.json
  python3 scripts/benchnest-ingest-mddb.py --mddb http://100.102.134.91:11023/v1 /tmp/x.mddb.json
"""
from __future__ import annotations
import argparse, json, urllib.request
from pathlib import Path

DEFAULT_MDDB = "http://100.102.134.91:11023/v1"

def to_doc(rec: dict) -> dict:
    meta = dict(rec.get("meta") or {})
    # flatten metrics into content; keep key meta fields
    if "metrics" in rec and isinstance(rec["metrics"], dict):
        for k,v in rec["metrics"].items():
            if k not in meta and isinstance(v,(str,int,float,bool)):
                meta[k]=v
    # mddb expects meta values as []string
    meta_out = {}
    for k,v in meta.items():
        if isinstance(v, list):
            meta_out[k]=[str(x) for x in v]
        else:
            meta_out[k]=[str(v)]
    return {
        "collection": rec.get("collection","benchnest"),
        "key": rec["key"],
        "lang": rec.get("lang","en"),
        "contentMd": rec.get("content_md") or rec.get("contentMd") or "",
        "meta": meta_out,
    }

def push(doc: dict, mddb: str) -> dict:
    body=json.dumps(doc).encode()
    req=urllib.request.Request(f"{mddb}/add", data=body, headers={"Content-Type":"application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read())

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('sidecars', nargs='+')
    ap.add_argument('--mddb', default=DEFAULT_MDDB)
    ap.add_argument('--dry-run', action='store_true')
    args=ap.parse_args()
    for arg in args.sidecars:
        for rec in json.loads(Path(arg).read_text(encoding='utf-8')):
            doc=to_doc(rec)
            if args.dry_run:
                print(json.dumps({"dry_run":True,"key":doc["key"],"collection":doc["collection"]}))
            else:
                res=push(doc, args.mddb)
                print(json.dumps({"ok":True,"key":doc["key"],"result":res}, ensure_ascii=False))

if __name__=='__main__':
    main()
