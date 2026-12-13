#!/usr/bin/env python3
"""lesson-polish-run 2026-12-12 — 23x R1:overdue re-file.

Re-files each flagged lesson via POST /lesson upsert with format=wikitext.
- next_review = today+7+sha1(slug)%7 (stagger 2026-12-19..25 — the
  anti-mass-alignment rule from 12-03/12-08/12-10/12-11).
- no_th=True on Thai-bearing lessons (skip re-translate, byte-identical
  body; meta.no_th only persists when the write lands Thai-free, so no
  wrongful exemption is minted). OMITTED on Thai-free non-exempt lessons
  so the door's free LiteLLM leg can still run.
- source: meta.source preserved when in LESSON_SOURCES; 'session-history'
  maps to 'mining' (first-class valid provenance, honest mapping).
"""
import hashlib
import json
import re
import sys
import urllib.request
from datetime import date, timedelta
from pathlib import Path

API = "https://idc03.taila0626a.ts.net:10000/lesson"
SNAP = Path(".dispatch-scratch/lessons-list.json")
AUDIT = Path(".dispatch-scratch/audit-refresh.json")
OUT = Path(".dispatch-scratch/run-results-20261212.json")

VALID_SOURCES = {"chat", "voice", "link", "mining"}
SOURCE_MAP = {"session-history": "mining", "trip-planning": "link"}
TH = re.compile(r"[\u0e00-\u0e7f]")


def post(body: dict, timeout: int = 240) -> dict:
    req = urllib.request.Request(
        API, data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json"})
    return json.loads(urllib.request.urlopen(req, timeout=timeout).read())


def stagger(slug: str) -> str:
    off = int(hashlib.sha1(slug.encode()).hexdigest(), 16) % 7
    return (date.today() + timedelta(days=7 + off)).isoformat()


def plan(slug: str, l: dict) -> dict:
    meta = l.get("meta") or {}
    content = l["content"]
    src = meta.get("source") or "chat"
    if src not in VALID_SOURCES:
        src = SOURCE_MAP.get(src, "chat")
    thai_bearing = bool(TH.search(content))
    already_exempt = bool(l.get("no_th"))
    body = {
        "topic": l["topic"],
        "content": content,
        "level": l["level"],
        "source": src,
        "status": l.get("status") or "open",
        "next_review": stagger(slug),
        "format": "wikitext",
        "from": "devin",
    }
    # no_th=True skips the translate leg. Only send it when the content
    # is Thai-bearing (preserve section) or already exempt — never on a
    # Thai-free non-exempt lesson (would mint a wrongful exemption).
    if thai_bearing or already_exempt:
        body["no_th"] = True
    return body


def main() -> int:
    lessons = {l["slug"]: l for l in json.loads(SNAP.read_text())["lessons"]}
    flagged = json.loads(AUDIT.read_text())["polish_rows"]
    results = []
    for r in flagged:
        slug = r["slug"]
        if "R1:overdue" not in r["flags"]:
            results.append({"slug": slug, "error":
                            f"unexpected flags {r['flags']} — skipped"})
            print(f"{slug}: SKIP unexpected flags {r['flags']}",
                  file=sys.stderr)
            continue
        l = lessons[slug]
        body = plan(slug, l)
        try:
            resp = post(body)
            results.append({"slug": slug, "topic": l["topic"],
                            "next_review": body["next_review"],
                            "no_th": body.get("no_th"),
                            "source": body["source"],
                            "content_delta": 0,
                            "resp": resp})
            act = resp.get("action", "?")
            print(f"{slug}: {resp.get('message')} action={act} "
                  f"th={resp.get('th')} nr={body['next_review']}")
            if act == "created":
                print(f"{slug}: !!! CREATED not updated — dup hazard",
                      file=sys.stderr)
        except Exception as e:  # noqa: BLE001
            results.append({"slug": slug, "topic": l.get("topic"),
                            "error": str(e)})
            print(f"{slug}: ERROR {e}", file=sys.stderr)
    OUT.write_text(json.dumps(results, indent=1, ensure_ascii=False))
    errs = [r for r in results if r.get("error")]
    print(f"done: {len(results)} writes, {len(errs)} errors -> {OUT}")
    return 1 if errs else 0


if __name__ == "__main__":
    sys.exit(main())
