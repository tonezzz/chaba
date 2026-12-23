#!/usr/bin/env python3
"""lesson-polish-run 2026-12-11 — R1:overdue re-file + 1x R3:no-pointer.

Re-files each flagged lesson via POST /lesson upsert with format=wikitext.
- 28x R1:overdue: byte-identical body, staggered next_review = today+7+sha1%7.
- 1x R3:no-pointer (lesson-61a68f0ff43e devjev): additive SSOT/KB pointer
  line appended to EN body tail (Thai-free => tail == inside-EN-body),
  next_review preserved at 2027-01-09 (not overdue).
no_th: True for Thai-bearing + already-exempt lessons (skips re-translate,
mints no exemption); OMITTED for the 2 Thai-free non-exempt lessons so the
door's free LiteLLM translation leg can still run (12-08 precedent — a
no_th write on Thai-free content would mint a wrongful R5 exemption).
"""
import hashlib
import json
import re
import sys
import urllib.request
from datetime import date, timedelta
from pathlib import Path

API = "https://idc03.taila0626a.ts.net:10000/lesson"
SNAP = Path(".dispatch-scratch/list-20261211.json")
OUT = Path(".dispatch-scratch/run-results-20261211.json")

DEVJEV_POINTER = (
    "\n\n'''SSOT/KB pointer:''' design review + publish trail — "
    "docs/ssot/jobs/experiments/2026-11-26-ncm-code-blocks-design-review.yml, "
    "docs/ssot/jobs/experiments/2026-11-27-ncm-variant-b-p3-shadow.yml; "
    "publish card docs/ssot/kanban/cards/devjev-education-publish.yml "
    "(OPS-2155); KB docs/kb/jev-code-decision.md (OPS-0825), "
    "docs/kb/ncm-jev-nest-exploration-procedure.md."
)

# slug -> (action, next_review_override or None=stagger, no_th or None=omit)
ACTIONS = {
    "lesson-01ce25840fd0": ("refile", None, True),
    "lesson-021c1115f64a": ("refile", None, None),   # Thai-free, non-exempt
    "lesson-263eef1b54f3": ("refile", None, True),
    "lesson-299755d6d6fa": ("refile", None, True),
    "lesson-34d534c1f525": ("refile", None, True),  # Thai-free, exempt
    "lesson-51569f4faa8f": ("refile", None, True),
    "lesson-5f11787309ee": ("refile", None, True),
    "lesson-601ae55c3bba": ("refile", None, True),
    "lesson-61a68f0ff43e": ("pointer", "2027-01-09", True),
    "lesson-6b97f4617b12": ("refile", None, True),
    "lesson-8a595342ffa9": ("refile", None, True),
    "lesson-8ff14a0af65f": ("refile", None, True),
    "lesson-91c9501b4ba5": ("refile", None, True),
    "lesson-9559d7a3e16e": ("refile", None, True),
    "lesson-95610f8e4c00": ("refile", None, True),
    "lesson-a0c4dda93e72": ("refile", None, True),
    "lesson-a75e0e78d835": ("refile", None, True),
    "lesson-ad209dd0ef19": ("refile", None, None),  # Thai-free, non-exempt
    "lesson-b1ae05d0856f": ("refile", None, True),
    "lesson-c0dba8521398": ("refile", None, True),
    "lesson-c1f2f06ac5ac": ("refile", None, True),
    "lesson-c5d028344307": ("refile", None, True),
    "lesson-c81fa66280af": ("refile", None, True),
    "lesson-cdf16adca87b": ("refile", None, True),
    "lesson-dffe269a27c5": ("refile", None, True),
    "lesson-e28c8a7bef45": ("refile", None, True),
    "lesson-edde193739f5": ("refile", None, True),
    "lesson-fe9ce7525b69": ("refile", None, True),
    "lesson-feaeaddd9feb": ("refile", None, True),
}

VALID_SOURCES = {"chat", "voice", "link", "mining"}


def post(body: dict, timeout: int = 240) -> dict:
    req = urllib.request.Request(
        API, data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json"})
    return json.loads(urllib.request.urlopen(req, timeout=timeout).read())


def stagger(slug: str) -> str:
    off = int(hashlib.sha1(slug.encode()).hexdigest(), 16) % 7
    return (date.today() + timedelta(days=7 + off)).isoformat()


def build(slug: str, l: dict):
    action, nr_override, no_th = ACTIONS[slug]
    meta = l.get("meta") or {}
    content = l["content"]
    if action == "pointer":
        if "SSOT/KB pointer:" in content:
            raise SystemExit(f"{slug}: pointer already present — abort")
        content = content + DEVJEV_POINTER
    src = meta.get("source") or "chat"
    if src not in VALID_SOURCES:
        src = "chat"  # door validates; session-history source -> chat
    body = {
        "topic": l["topic"],
        "content": content,
        "level": l["level"],
        "source": src,
        "status": l.get("status") or "open",
        "next_review": nr_override or stagger(slug),
        "format": "wikitext",
        "from": "devin",
    }
    if no_th is not None:
        body["no_th"] = no_th
    return body


def main() -> int:
    verify_only = "--verify" in sys.argv
    lessons = {l["slug"]: l for l in json.loads(SNAP.read_text())["lessons"]}
    results = []
    for slug, (action, nr_override, no_th) in ACTIONS.items():
        l = lessons[slug]
        if verify_only:
            results.append({"slug": slug, "action": action})
            continue
        body = build(slug, l)
        try:
            r = post(body)
            results.append({"slug": slug, "topic": l["topic"],
                            "action": action,
                            "next_review": body["next_review"],
                            "content_delta": len(body["content"]) - len(l["content"]),
                            "resp": r})
            print(f"{slug}: {r.get('message')} (th={r.get('th')}, "
                  f"delta={results[-1]['content_delta']})")
        except Exception as e:  # noqa: BLE001
            results.append({"slug": slug, "topic": l["topic"],
                            "action": action, "error": str(e)})
            print(f"{slug}: ERROR {e}", file=sys.stderr)
    OUT.write_text(json.dumps(results, indent=1, ensure_ascii=False))
    errs = [r for r in results if r.get("error")]
    print(f"done: {len(results)} writes, {len(errs)} errors -> {OUT}")
    return 1 if errs else 0


if __name__ == "__main__":
    sys.exit(main())
