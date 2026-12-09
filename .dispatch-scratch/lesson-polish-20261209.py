#!/usr/bin/env python3
"""lesson-polish pass 2026-12-09 — staged runner (--plan/--run/--verify).

Fresh audit (op:list content=1, 286 lessons): 12 R1/R3/R4 flags —
  9x R1:overdue (next_review=2026-12-08) -> re-file identical wikitext
    with staggered next_review = 2026-12-16 + sha1(slug)%7.
  3x R3:no-pointer -> additive 'SSOT/KB pointer:' line; for the one
    lesson with a Thai section the pointer goes BEFORE '=== ไทย ==='.

no_th handling (board-api do_lesson):
  - content already has Thai  -> no_th=True (skips redundant re-translate;
    thai_free=False so no exemption is minted)
  - Thai-free + meta.no_th    -> no_th=True (preserves exemption)
  - Thai-free + NOT exempt    -> omit no_th: door's _gemini_thai leg tries
    to append === ไทย ===; failure leaves lesson Thai-free, no wrongful
    exemption (meta.no_th only set when body asks AND lands thai_free).
"""
import hashlib
import json
import sys
import time
import urllib.request
from datetime import date, timedelta
from pathlib import Path

API = "https://idc03.taila0626a.ts.net:10000/lesson"
ROOT = Path(__file__).resolve().parent.parent
SCRATCH = ROOT / ".dispatch-scratch"
LIST_SNAP = SCRATCH / "list-20261209.json"

# slug -> next_review override (R1) ; R3 slugs keep existing next_review
R1_SLUGS = [
    "lesson-14b954a10af8", "lesson-4fb9d2ceaa33", "lesson-620e9fdf3aff",
    "lesson-751096f30ede", "lesson-a3c239d5b1ed", "lesson-b08308a3819d",
    "lesson-ba2db0f8e0a7", "lesson-c3cf65922e93", "lesson-e1e15af7e11d",
]

R3_EDITS = {
    # owncloud-vs-gdrive — Thai-free, non-exempt -> omit no_th
    "lesson-2a11d7733e0f": (
        "\n\n'''SSOT/KB pointer:''' follow-up card "
        "<code>iphone-slip-ingest-immich</code> (the photo-pipeline "
        "read-access fix named in the verdict); Drive/backup ops context "
        "in <code>docs/kb/google-drive-backup-troubleshooting.md</code>.",
        "append", False),
    # candlestick cheatsheet — has Thai; pointer BEFORE === ไทย ===
    "lesson-552bed5c398b": (
        "\n\n'''SSOT/KB pointer:''' backtester promotion card "
        "<code>candlestick-backtester-tooling</code>; trade stack SSOT "
        "<code>docs/ssot/apps/ssot.apps.trade.yml</code>; sibling eval "
        "lessons <code>Education:Gold-Step-Ladder-Strategy-Evaluation</code>, "
        "<code>Education:Gold-Thb-Usd-Hypothesis-Eval-2026-12</code>.",
        "before_thai", True),
    # gold step-ladder — Thai-free, non-exempt -> omit no_th
    "lesson-6b1be864c39d": (
        "\n\n'''SSOT/KB pointer:''' backtest script "
        "<code>experiments/gold-thb-usd-causality/eval_steps.py</code>; "
        "causality job trail "
        "<code>docs/ssot/jobs/experiments/2026-08-26-gold-thb-usd-causality.yml</code>; "
        "follow-up cards <code>ylg-gold-wallet-sell-spread-measure</code>, "
        "<code>gold-step-advisor-morning-brief</code>; trade stack SSOT "
        "<code>docs/ssot/apps/ssot.apps.trade.yml</code>; sibling "
        "<code>Education:Gold-Thb-Usd-Strategy-Ideas</code>.",
        "append", False),
}

BASE_REVIEW = date(2026, 12, 16)  # today+7


def staggered_review(slug: str) -> str:
    off = int(hashlib.sha1(slug.encode()).hexdigest(), 16) % 7
    return (BASE_REVIEW + timedelta(days=off)).isoformat()


def api(body: dict, timeout: int = 240) -> dict:
    req = urllib.request.Request(
        API, data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json"})
    return json.loads(
        urllib.request.urlopen(req, timeout=timeout).read().decode())


def load_lessons() -> dict:
    d = json.loads(LIST_SNAP.read_text())
    return {l["slug"]: l for l in d.get("lessons", [])}


def has_thai(content: str) -> bool:
    return bool(__import__("re").search(r"[\u0e00-\u0e7f]", content or ""))


def payload_for(lesson: dict, content: str, next_review: str = "",
                no_th: bool = False) -> dict:
    meta = lesson.get("meta") or {}
    body = {
        "topic": lesson["topic"],
        "content": content,
        "level": lesson.get("level") or meta.get("level") or "working",
        "source": meta.get("source") or "chat",
        "format": "wikitext",
    }
    if next_review:
        body["next_review"] = next_review
    if no_th:
        body["no_th"] = True
    return body


def decide_no_th(lesson: dict) -> bool:
    """True -> pass no_th (has Thai, or Thai-free exempt). False -> omit
    so the door may translate a Thai-free non-exempt lesson."""
    c = lesson.get("content") or ""
    if has_thai(c):
        return True
    return bool(lesson.get("no_th") or
                (lesson.get("meta") or {}).get("no_th"))


def main() -> int:
    mode = sys.argv[1] if len(sys.argv) > 1 else "--plan"
    lessons = load_lessons()
    plan = []

    for slug in R1_SLUGS:
        l = lessons[slug]
        nr = staggered_review(slug)
        plan.append((slug, l["topic"], "R1", nr,
                     payload_for(l, l["content"], next_review=nr,
                                 no_th=decide_no_th(l))))
    for slug, (ptr, where, _explicit) in R3_EDITS.items():
        l = lessons[slug]
        c = l["content"]
        if where == "before_thai":
            marker = "\n\n----\n\n=== ไทย ==="
            assert marker in c, f"{slug}: Thai marker not found"
            new_content = c.replace(marker, ptr + marker, 1)
        else:
            new_content = c.rstrip() + ptr + "\n"
        plan.append((slug, l["topic"], "R3", "(preserve)",
                     payload_for(l, new_content, no_th=decide_no_th(l))))

    if mode == "--plan":
        for slug, topic, kind, nr, body in plan:
            l = lessons[slug]
            extra = ""
            if kind == "R3":
                extra = (f" content {len(l['content'])} -> "
                         f"{len(body['content'])}")
            print(f"{kind} {slug} {topic!r} next_review={nr} "
                  f"src={body['source']} no_th={body.get('no_th')}"
                  f" thai={has_thai(l['content'])}{extra}")
        return 0

    if mode == "--run":
        results = []
        for slug, topic, kind, nr, body in plan:
            try:
                r = api(body)
                results.append({"slug": slug, "kind": kind,
                                "ok": True, "resp": r})
                print(f"OK {kind} {slug}: {r.get('message', '')[:100]}",
                      flush=True)
            except Exception as e:  # noqa: BLE001
                results.append({"slug": slug, "kind": kind,
                                "ok": False, "err": str(e)[:400]})
                print(f"FAIL {kind} {slug}: {e}", flush=True)
            time.sleep(2.0)
        (SCRATCH / "run-results-20261209.json").write_text(
            json.dumps(results, indent=1))
        bad = [r for r in results if not r["ok"]]
        print(f"done: {len(results) - len(bad)}/{len(results)} ok, "
              f"{len(bad)} failed")
        return 1 if bad else 0

    if mode == "--verify":
        d = api({"op": "list", "content": 1})
        (SCRATCH / "list-after.json").write_text(json.dumps(d))
        print(f"verify: re-listed {len(d.get('lessons', []))} lessons")
        return 0

    print("usage: --plan | --run | --verify", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
