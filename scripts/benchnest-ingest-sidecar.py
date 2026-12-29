#!/usr/bin/env python3
"""Print/prepare BenchNest sidecar records for mddb ingestion (no secrets).

The actual mddb write is done by an agent/tooling step (mddb.add_document).
This tool validates and emits JSONL records.

Usage:
  python3 scripts/benchnest-ingest-sidecar.py /tmp/bench-kanban-triage-*.mddb.json
"""
from __future__ import annotations
import json, sys
from pathlib import Path

def main():
    if len(sys.argv) < 2:
        print("usage: benchnest-ingest-sidecar.py <sidecar.json>...", file=sys.stderr); sys.exit(2)
    for arg in sys.argv[1:]:
        for rec in json.loads(Path(arg).read_text(encoding='utf-8')):
            # minimal validation
            for k in ("kind","key","lang","meta","content_md"):
                if k not in rec:
                    raise SystemExit(f"missing {k} in {arg}")
            print(json.dumps({"collection":"benchnest", **rec}, ensure_ascii=False))
if __name__=='__main__':
    main()
