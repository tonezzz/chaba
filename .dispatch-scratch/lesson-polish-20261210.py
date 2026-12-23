#!/usr/bin/env python3
"""lesson-polish-run 2026-12-10 — R1:overdue re-file pass.

Re-files each flagged lesson via POST /lesson upsert with format=wikitext
(byte-identical body), explicit staggered next_review override, and no_th
(Thai-bearing: skips re-translation, thai_free=False so no exemption is
minted; Thai-free exempt lesson keeps meta.no_th).
"""
import hashlib
import json
import sys
import urllib.request
from datetime import date, timedelta
from pathlib import Path

API = "https://idc03.taila0626a.ts.net:10000/lesson"
SNAP = Path("/tmp/lessons-list.json")
OUT = Path(".dispatch-scratch/run-results-20261210.json")

SLUGS = [
    "lesson-4dd48148b1be", "lesson-729dc156d0ac", "lesson-7eddec51195b",
    "lesson-7fd73f9d7e1f", "lesson-a2b76aec5181", "lesson-b07a50244414",
    "lesson-b7d512255c36", "lesson-b8d8bfd4de93",
]


def post(body: dict, timeout: int = 180) -> dict:
    req = urllib.request.Request(
        API, data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json"})
    return json.loads(urllib.request.urlopen(req, timeout=timeout).read())


def next_review(slug: str) -> str:
    off = int(hashlib.sha1(slug.encode()).hexdigest(), 16) % 7
    return (date.today() + timedelta(days=7 + off)).isoformat()


def main() -> int:
    verify_only = "--verify" in sys.argv
    lessons = {l["slug"]: l for l in json.loads(SNAP.read_text())["lessons"]}
    results = []
    for slug in SLUGS:
        l = lessons[slug]
        meta = l.get("meta") or {}
        nr = next_review(slug)
        if verify_only:
            results.append({"slug": slug, "next_review": l.get("next_review"),
                            "expected": nr, "ok": l.get("next_review") == nr})
            continue
        body = {
            "topic": l["topic"],
            "content": l["content"],
            "level": l["level"],
            "source": meta.get("source") or "chat",
            "status": l.get("status") or "open",
            "next_review": nr,
            "no_th": True,
            "format": "wikitext",
            "from": "devin",
        }
        try:
            r = post(body)
            results.append({"slug": slug, "topic": l["topic"],
                            "next_review": nr, "resp": r})
            print(f"{slug}: {r.get('message')}")
        except Exception as e:  # noqa: BLE001
            results.append({"slug": slug, "topic": l["topic"],
                            "next_review": nr, "error": str(e)})
            print(f"{slug}: ERROR {e}", file=sys.stderr)
    OUT.write_text(json.dumps(results, indent=1, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
