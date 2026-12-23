#!/usr/bin/env python3
"""lesson-polish-run 2026-12-15 — 40x R1:overdue re-file + 10x R3 pointer.

- R1:overdue -> /lesson upsert format=wikitext, byte-identical body,
  next_review = today+7+sha1(slug)%7 (stagger 2026-12-22..28).
- R3:no-pointer -> additive '''SSOT/KB pointer:''' line inserted at the
  end of the EN body, BEFORE the \n----\n=== ไทย === tail (tail-appended
  pointers get dropped on re-file). next_review preserved (2026-12-21).
- no_th=True on Thai-bearing or already-exempt lessons (skip translate
  leg, body verbatim); OMITTED on Thai-free non-exempt so the door's
  free TH leg can run (R5 bonus; failure degrades soft to EN-only).
"""
import hashlib
import json
import re
import sys
import urllib.request
from datetime import date, timedelta
from pathlib import Path

API = "https://idc03.taila0626a.ts.net:10000/lesson"
SNAP = Path(".dispatch-scratch/lessons-before-20261215.json")
AUDIT = Path(".dispatch-scratch/audit-before-20261215.json")
OUT = Path(".dispatch-scratch/run-results-20261215.json")

VALID_SOURCES = {"chat", "voice", "link", "mining"}
SOURCE_MAP = {"session-history": "mining", "trip-planning": "link"}
TH = re.compile(r"[\u0e00-\u0e7f]")
THAI_TAIL = "\n----\n\n=== ไทย ==="

POINTERS = {
    "lesson-052c6b21e8b8":
        "'''SSOT/KB pointer:''' executing cards OPS-2426 "
        "docs/ssot/kanban/cards/global-index-macro-bars-ingest-regime-le-dbcdb1.yml "
        "+ OPS-2427 docs/ssot/kanban/cards/global-markets-wave-2-china-japan-india-b8d2e8.yml; "
        "wave reports docs/reports/global-indexes-2026-12-14.md + "
        "docs/reports/global-markets-wave2-2026-12-14.md.",
    "lesson-17fe86e7f724":
        "'''SSOT/KB pointer:''' verdict report "
        "docs/reports/2026-12-14-signal-horizon-screen.md; machine grids "
        "docs/reports/2026-12-14-signal-screen-grid-daily.csv + "
        "docs/reports/2026-12-14-signal-screen-grid-intraday.csv; "
        "full-grid companion lesson Education:Signal-Screen-Full-Grid-2026-12-14; "
        "wave-3 robustness docs/reports/2026-12-14-signal-screen-wave3-robustness.md.",
    "lesson-44ace2043eae":
        "'''SSOT/KB pointer:''' pilot card OPS-2369 "
        "docs/ssot/kanban/cards/set-sector-rotation-eval-does-sector-mom-de7df9.yml; "
        "first results docs/reports/set-sector-rotation-2026-12-14.md + "
        "docs/reports/set-sector-paper-sector-mom12-regime6m-2026-12-14.json; "
        "monthly paper ledger card schedule-set-sector-paper-py-monthly-rer-95dd93.",
    "lesson-9b652df71562":
        "'''SSOT/KB pointer:''' auto-scoring loop card market-calls-auto-score "
        "(docs/ssot/kanban/cards/market-calls-auto-score.yml); eligible-cell canon "
        "Education:Signal-Horizon-Screen + Education:Signal-Screen-Full-Grid-2026-12-14; "
        "call-language sources docs/reports/2026-12-14-set-overnight-intraday-decomposition.md "
        "(OPS-2442) + docs/reports/2026-12-14-signal-screen-wave3-robustness.md.",
    "lesson-a45b352a99f4":
        "'''SSOT/KB pointer:''' report "
        "docs/reports/2026-12-14-signal-screen-wave3-robustness.md; grids "
        "docs/reports/2026-12-14-screen-robust-costs.csv + "
        "docs/reports/2026-12-14-screen-robust-stability.csv + "
        "docs/reports/2026-12-14-screen-robust-ensemble.csv + "
        "docs/reports/2026-12-14-gold-intraday-grid.csv; verdict sibling "
        "Education:Signal-Horizon-Screen.",
    "lesson-b8f82e334434":
        "'''SSOT/KB pointer:''' DevJev program home ncm-code-blocks/devjev/ "
        "(renderer.py, verifier.py, selftest.py, devjev.spec.yml) + concept "
        "ncm-code-blocks/devjev-concept.md; concept lesson Education:DevJev; "
        "process sibling lesson devjev-research-efficiency-lessons.",
    "lesson-bee7ae9d5b3c":
        "'''SSOT/KB pointer:''' replay tools "
        "experiments/gold-thb-usd-causality/eval_mtf.py (--dump) + "
        "experiments/gold-thb-usd-causality/cost_overlay.py; approved-variant "
        "design card mtf-trend-overlay-gold-strategy "
        "(docs/ssot/kanban/cards/mtf-trend-overlay-gold-strategy.yml).",
    "lesson-dcfa04dfe8ad":
        "'''SSOT/KB pointer:''' machine-readable grids "
        "docs/reports/2026-12-14-signal-screen-grid-daily.csv + "
        "docs/reports/2026-12-14-signal-screen-grid-intraday.csv; verdict sibling "
        "Education:Signal-Horizon-Screen; robustness follow-up "
        "docs/reports/2026-12-14-signal-screen-wave3-robustness.md.",
    "lesson-e201f92b86ce":
        "'''SSOT/KB pointer:''' DevJev program home ncm-code-blocks/devjev/ "
        "(renderer.py, verifier.py, selftest.py, devjev.spec.yml) + concept "
        "ncm-code-blocks/devjev-concept.md; benchmark-process sibling lesson "
        "devjev-benchmark-ops-ansible; concept lesson Education:DevJev.",
    "lesson-f11c05565545":
        "'''SSOT/KB pointer:''' harvest card OPS-2442 "
        "docs/ssot/kanban/cards/set-overnight-harvest-study.yml; report "
        "docs/reports/2026-12-14-set-overnight-intraday-decomposition.md; "
        "toolkit experiments/gold-thb-usd-causality/research/overnight_decomp.py; "
        "call-language canon Education:Market-Calls-Scorecard.",
}


def post(body: dict, timeout: int = 300) -> dict:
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
        idx = content.rfind("=== ไทย ===")
        if idx == -1:
            return content.rstrip() + "\n\n" + pointer + "\n"
        head = content[:idx]
        sep = head.rfind("----")
        if sep != -1:
            return head[:sep].rstrip() + "\n\n" + pointer + "\n\n" + content[sep:]
        return head.rstrip() + "\n\n" + pointer + "\n\n" + content[idx:]
    return content[:idx].rstrip() + "\n\n" + pointer + "\n" + content[idx:]


def main() -> int:
    lessons = {l["slug"]: l for l in json.loads(SNAP.read_text())}
    flagged = json.loads(AUDIT.read_text())["polish_rows"]
    results = []
    for i, r in enumerate(flagged):
        slug = r["slug"]
        flags = r["flags"]
        need_r1 = any(f.startswith("R1:") for f in flags)
        need_r3 = "R3:no-pointer" in flags
        l = lessons[slug]
        meta = l.get("meta") or {}
        content = l["content"]
        actions = []
        if need_r3:
            if slug not in POINTERS:
                results.append({"slug": slug, "error":
                                "R3 flagged but no pointer drafted — skipped"})
                print(f"{slug}: SKIP R3 no pointer", file=sys.stderr)
                continue
            content = add_pointer(content, POINTERS[slug])
            actions.append("r3")
        src = meta.get("source") or l.get("source") or "chat"
        if src not in VALID_SOURCES:
            src = SOURCE_MAP.get(src, "chat")
        thai_bearing = bool(TH.search(content))
        already_exempt = bool(l.get("no_th") or meta.get("no_th"))
        body = {
            "topic": l["topic"],
            "content": content,
            "level": l["level"],
            "source": src,
            "status": l.get("status") or meta.get("status") or "open",
            "format": "wikitext",
            "from": "devin",
        }
        if need_r1:
            body["next_review"] = stagger(slug)
            actions.insert(0, "r1")
        else:
            nr = l.get("next_review") or meta.get("next_review")
            if nr:
                body["next_review"] = nr
        if thai_bearing or already_exempt:
            body["no_th"] = True
        try:
            resp = post(body)
            delta = len(body["content"]) - len(l["content"])
            results.append({"slug": slug, "topic": l["topic"],
                            "actions": actions,
                            "next_review": body.get("next_review"),
                            "no_th": body.get("no_th"),
                            "content_delta": delta,
                            "resp": resp})
            act = resp.get("action", "?")
            print(f"{slug}: {'+'.join(actions)} {resp.get('message')} "
                  f"action={act} th={resp.get('th')} "
                  f"nr={body.get('next_review')} d={delta:+d}",
                  flush=True)
            if act == "created":
                print(f"{slug}: !!! CREATED not updated — dup hazard",
                      file=sys.stderr)
        except Exception as e:  # noqa: BLE001
            results.append({"slug": slug, "topic": l.get("topic"),
                            "actions": actions, "error": str(e)})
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
