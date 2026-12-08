#!/usr/bin/env python3
"""lesson-polish pass 2026-12-08 — staged runner (--plan/--run/--verify).

17 R1/R3/R4 flags from the 2026-12-08 audit:
  14x R1:overdue (all next_review=2026-12-07) -> re-file identical
    wikitext content with staggered next_review = 2026-12-15 + sha1(slug)%7.
  3x  R3:no-pointer (gold-* + systematic-strategy lessons, all Thai-free)
    -> additive 'SSOT/KB pointer:' line appended to EN body, re-filed
    preserving next_review=2026-12-14 and meta.no_th exemptions.

Write door: POST {"op-less"} -> POST /lesson {topic, content, level,
source, next_review?, no_th?, format:"wikitext"} — content is the
wiki-source wikitext body verbatim; format=wikitext keeps the sink +
MDDB mirror from html_to_wikitext-mangling it. no_th:true on every
re-file except the one Thai-free NON-exempt lesson (5fbb6a6e50b8) so
the door's free-translation leg can still try to give it a ไทย section
without minting a wrongful exemption.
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
LIST_SNAP = SCRATCH / "list-before.json"

R1_SLUGS = [
    "lesson-049482bc8bc7", "lesson-06ecd4245705", "lesson-163c276cd838",
    "lesson-20426bdf933b", "lesson-38e0e5554998", "lesson-3da75cff08b2",
    "lesson-4cd98cb67e49", "lesson-82264918f8e9", "lesson-857690e2fb8c",
    "lesson-a07842afb644", "lesson-a13d6913fa2f", "lesson-b1d67e8abe4d",
    "lesson-c9aec5da771d", "lesson-f3529160993a",
]

# slug -> (pointer_line, pass_no_th, preserve_next_review)
R3_EDITS = {
    "lesson-5fbb6a6e50b8": (
        "\n\n'''SSOT/KB pointer:''' gold strategy stack SSOT "
        "<code>docs/ssot/apps/ssot.apps.trade.yml</code>; OOS validation "
        "card <code>paper-trade-new-ideas-gold-strategy-oos-c5cc03</code>; "
        "causality job trail "
        "<code>docs/ssot/jobs/experiments/2026-08-26-gold-thb-usd-causality.yml</code>.",
        False, True),
    "lesson-c310f06a931f": (
        "\n\n'''SSOT/KB pointer:''' eval cards "
        "<code>lab-eval-usd-thb-34-00-34-05-mean-revers-3111ed</code> "
        "(OPS-2049) and "
        "<code>gold-lab-integrate-hypothesis-eval-data-3b7ec2</code> "
        "(OPS-2050); causality job trail "
        "<code>docs/ssot/jobs/experiments/2026-08-26-gold-thb-usd-causality.yml</code>; "
        "trade stack SSOT <code>docs/ssot/apps/ssot.apps.trade.yml</code>.",
        True, True),
    "lesson-ff5a0563bb48": (
        "\n\n'''SSOT/KB pointer:''' card "
        "<code>lab-eval-usd-thb-34-00-34-05-mean-revers-3111ed</code> "
        "(OPS-2049); integration follow-up "
        "<code>gold-lab-integrate-hypothesis-eval-data-3b7ec2</code> "
        "(OPS-2050); causality job trail "
        "<code>docs/ssot/jobs/experiments/2026-08-26-gold-thb-usd-causality.yml</code>; "
        "sibling <code>Education:Gold-Thb-Usd-Strategy-Ideas</code>.",
        True, True),
}

BASE_REVIEW = date(2026, 12, 15)  # today+7


def staggered_review(slug: str) -> str:
    off = int(hashlib.sha1(slug.encode()).hexdigest(), 16) % 7
    return (BASE_REVIEW + timedelta(days=off)).isoformat()


def api(body: dict, timeout: int = 150) -> dict:
    req = urllib.request.Request(
        API, data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json"})
    return json.loads(
        urllib.request.urlopen(req, timeout=timeout).read().decode())


def load_lessons() -> dict:
    if LIST_SNAP.exists():
        d = json.loads(LIST_SNAP.read_text())
    else:
        d = api({"op": "list", "content": 1})
        LIST_SNAP.write_text(json.dumps(d))
    return {l["slug"]: l for l in d.get("lessons", [])}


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


def main() -> int:
    mode = sys.argv[1] if len(sys.argv) > 1 else "--plan"
    lessons = load_lessons()
    plan = []

    for slug in R1_SLUGS:
        l = lessons[slug]
        nr = staggered_review(slug)
        plan.append((slug, l["topic"], "R1", nr,
                     payload_for(l, l["content"], next_review=nr,
                                 no_th=True)))
    for slug, (ptr, no_th, _preserve) in R3_EDITS.items():
        l = lessons[slug]
        new_content = l["content"].rstrip() + ptr + "\n"
        plan.append((slug, l["topic"], "R3", "(preserve)",
                     payload_for(l, new_content, no_th=no_th)))

    if mode == "--plan":
        for slug, topic, kind, nr, body in plan:
            extra = ""
            if kind == "R3":
                extra = f" content {len(lessons[slug]['content'])} -> {len(body['content'])}"
            print(f"{kind} {slug} {topic!r} next_review={nr} "
                  f"src={body['source']} no_th={body.get('no_th')}{extra}")
        return 0

    if mode == "--run":
        results = []
        for slug, topic, kind, nr, body in plan:
            try:
                r = api(body)
                results.append({"slug": slug, "kind": kind,
                                "ok": True, "resp": r})
                print(f"OK {kind} {slug}: {r.get('message','')[:100]}",
                      flush=True)
            except Exception as e:  # noqa: BLE001
                results.append({"slug": slug, "kind": kind,
                                "ok": False, "err": str(e)[:400]})
                print(f"FAIL {kind} {slug}: {e}", flush=True)
            time.sleep(1.5)  # be polite to the wiki API + free-tier TH
        (SCRATCH / "run-results.json").write_text(
            json.dumps(results, indent=1))
        bad = [r for r in results if not r["ok"]]
        print(f"done: {len(results)-len(bad)}/{len(results)} ok, "
              f"{len(bad)} failed")
        return 1 if bad else 0

    print("usage: --plan | --run", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
