#!/usr/bin/env python3
"""lesson-polish-run 2026-12-13 — 26x R1:overdue re-file + 4x R3 pointer.

- R1:overdue -> /lesson upsert format=wikitext, byte-identical body,
  next_review = today+7+sha1(slug)%7 (stagger 2026-12-20..26).
- R3:no-pointer -> additive '''SSOT/KB pointer:''' line inserted at the
  end of the EN body, BEFORE the \n----\n=== ไทย === tail (tail-appended
  pointers get dropped on re-file). next_review preserved (2026-12-19).
- no_th=True on Thai-bearing or already-exempt lessons (skip translate
  leg, body verbatim); OMITTED on Thai-free non-exempt so the door's
  free TH leg can run (R5 bonus).
- source mapped into LESSON_SOURCES when needed (none expected).
"""
import hashlib
import json
import re
import sys
import urllib.request
from datetime import date, timedelta
from pathlib import Path

API = "https://idc03.taila0626a.ts.net:10000/lesson"
SNAP = Path(".dispatch-scratch/lessons-snapshot.json")
AUDIT = Path(".dispatch-scratch/audit-refresh-20261213.json")
OUT = Path(".dispatch-scratch/run-results-20261213.json")

VALID_SOURCES = {"chat", "voice", "link", "mining"}
SOURCE_MAP = {"session-history": "mining", "trip-planning": "link"}
TH = re.compile(r"[\u0e00-\u0e7f]")
THAI_TAIL = "\n----\n\n=== ไทย ==="

POINTERS = {
    "lesson-2113593b0847":
        "'''SSOT/KB pointer:''' recorded decision executed — Phase-0 VI "
        "scorecard run + gated candidates: "
        "docs/ssot/jobs/analysis/2026-12-12-vi-score-phase0.yml; card "
        "docs/ssot/kanban/cards/vi-quant-hybrid-stock-framework-phase-0-77135e.yml.",
    "lesson-2b34e6957aa1":
        "'''SSOT/KB pointer:''' applied as the Layer-2 entry trigger in "
        "the VI-Quant hybrid framework (sibling lesson "
        "vi-quant-hybrid-framework) — executed dossier: "
        "docs/ssot/jobs/analysis/2026-12-12-vi-score-phase0.yml.",
    "lesson-2b82e8a7776e":
        "'''SSOT/KB pointer:''' manual reconciliation productized into "
        "the scheduled ylg-email-sync job — "
        "docs/ssot/jobs/experiments/2026-12-12-ylg-email-gold-position-sync.yml "
        "(card docs/ssot/kanban/cards/ylg-email-gold-position-sync.yml); "
        "consumers under ~/gold-eval/.",
    "lesson-804158548706":
        "'''SSOT/KB pointer:''' canon feeds the gold-strategy MTF "
        "overlay design — card "
        "docs/ssot/kanban/cards/mtf-trend-overlay-gold-strategy.yml "
        "(resample of experiments/gold-thb-usd-causality daily bars).",
}


def post(body: dict, timeout: int = 240) -> dict:
    req = urllib.request.Request(
        API, data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json"})
    return json.loads(urllib.request.urlopen(req, timeout=timeout).read())


def stagger(slug: str) -> str:
    off = int(hashlib.sha1(slug.encode()).hexdigest(), 16) % 7
    return (date.today() + timedelta(days=7 + off)).isoformat()


def add_pointer(content: str, pointer: str) -> str:
    """Insert pointer at end of EN body, before the Thai tail."""
    idx = content.rfind(THAI_TAIL)
    if idx == -1:
        # fall back: before === ไทย === marker or plain append
        idx = content.rfind("=== ไทย ===")
        if idx == -1:
            return content.rstrip() + "\n\n" + pointer + "\n"
        # back up over the ---- separator line
        head = content[:idx]
        sep = head.rfind("----")
        if sep != -1:
            return head[:sep].rstrip() + "\n\n" + pointer + "\n\n" + content[sep:]
        return head.rstrip() + "\n\n" + pointer + "\n\n" + content[idx:]
    return content[:idx].rstrip() + "\n\n" + pointer + "\n" + content[idx:]


def plan(slug: str, l: dict, action: str) -> dict:
    meta = l.get("meta") or {}
    content = l["content"]
    if action == "r3":
        content = add_pointer(content, POINTERS[slug])
    src = meta.get("source") or l.get("source") or "chat"
    if src not in VALID_SOURCES:
        src = SOURCE_MAP.get(src, "chat")
    thai_bearing = bool(TH.search(content))
    already_exempt = bool(l.get("no_th"))
    body = {
        "topic": l["topic"],
        "content": content,
        "level": l["level"],
        "source": src,
        "status": l.get("status") or meta.get("status") or "open",
        "format": "wikitext",
        "from": "devin",
    }
    if action == "r1":
        body["next_review"] = stagger(slug)
    else:
        # R3: keep the existing review date (not overdue — preserve)
        nr = l.get("next_review") or meta.get("next_review")
        if nr:
            body["next_review"] = nr
    if thai_bearing or already_exempt:
        body["no_th"] = True
    return body


def main() -> int:
    lessons = {l["slug"]: l for l in json.loads(SNAP.read_text())}
    flagged = json.loads(AUDIT.read_text())["polish_rows"]
    results = []
    # probe flag: first write must succeed before batching
    for i, r in enumerate(flagged):
        slug = r["slug"]
        flags = r["flags"]
        if "R1:overdue" in flags:
            action = "r1"
        elif "R3:no-pointer" in flags and slug in POINTERS:
            action = "r3"
        else:
            results.append({"slug": slug, "error":
                            f"unexpected flags {flags} — skipped"})
            print(f"{slug}: SKIP unexpected flags {flags}",
                  file=sys.stderr)
            continue
        l = lessons[slug]
        body = plan(slug, l, action)
        try:
            resp = post(body)
            delta = len(body["content"]) - len(l["content"])
            results.append({"slug": slug, "topic": l["topic"],
                            "action": action,
                            "next_review": body.get("next_review"),
                            "no_th": body.get("no_th"),
                            "content_delta": delta,
                            "resp": resp})
            act = resp.get("action", "?")
            print(f"{slug}: {action} {resp.get('message')} action={act} "
                  f"th={resp.get('th')} nr={body.get('next_review')} "
                  f"d={delta:+d}")
            if act == "created":
                print(f"{slug}: !!! CREATED not updated — dup hazard",
                      file=sys.stderr)
        except Exception as e:  # noqa: BLE001
            results.append({"slug": slug, "topic": l.get("topic"),
                            "action": action, "error": str(e)})
            print(f"{slug}: ERROR {e}", file=sys.stderr)
            if i == 0:
                print("probe write failed — aborting batch", file=sys.stderr)
                OUT.write_text(json.dumps(results, indent=1,
                                          ensure_ascii=False))
                return 2
    OUT.write_text(json.dumps(results, indent=1, ensure_ascii=False))
    errs = [r for r in results if r.get("error")]
    print(f"done: {len(results)} writes, {len(errs)} errors -> {OUT}")
    return 1 if errs else 0


if __name__ == "__main__":
    sys.exit(main())
