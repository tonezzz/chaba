#!/usr/bin/env python3
"""lesson-polish-run 2026-12-16 — apply R1/R3/R4 fixes via POST /lesson.

R1:overdue  -> verbatim wikitext re-file, next_review = today+7+sha1(slug)%7
R3:no-pointer -> additive '''SSOT/KB pointer:''' line before the
               ---- / === ไทย === tail (or appended when Thai-free)
no_th rule  -> Thai-bearing: True (verbatim, no re-translate);
               Thai-free non-exempt: omit (door's LiteLLM Thai leg runs);
               Thai-free exempt: True.
R3 lessons keep their existing next_review (no override -> preserved).
"""
import hashlib
import json
import re
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from pathlib import Path

API = "https://idc03.taila0626a.ts.net:10000/lesson"
TODAY = date(2026, 12, 16)
OUT = Path(".dispatch-scratch/run-results-20261216.json")

sys.path.insert(0, "scripts")
import importlib.util
spec = importlib.util.spec_from_file_location("la", "scripts/lessons-audit.py")
la = importlib.util.module_from_spec(spec)
spec.loader.exec_module(la)

import yaml
EXEMPT = set((yaml.safe_load(open("scripts/lesson-thai-exceptions.yml")) or {})
             .get("exceptions", {}).keys())

POINTERS = {
    "lesson-4d76ffa8d651": "backtest reports docs/reports/set-screen-backtest-2026-12-15.md + docs/reports/set-trail-backtest-2026-12-15.md; harness experiments/gold-thb-usd-causality/live/set_screen_backtest.py + set_trail_backtest.py + set_stock_screen.py; daily job ssot.jobs.yml id=set-stock-screen (OPS-2222; cards set-trading-strategy + set-stock-jobs-pit-review).",
    "lesson-d5acd3243e17": "harness ansible/lib-bench/lib_bench.py + ansible/playbooks/lib-bench.yml + pinned fixtures ansible/lib-bench/assets/; run ledger docs/reports/lib-bench/2026-12-15-run1/; spec card docs/ssot/kanban/cards/lib-bench-fleet-library-eval.yml (BEN-2520).",
}

THAI_TAIL = re.compile(r"(?m)^----\s*$")


def post(body, timeout=300):
    req = urllib.request.Request(
        API, data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json"})
    return json.loads(urllib.request.urlopen(req, timeout=timeout).read().decode())


def stagger(slug):
    off = int(hashlib.sha1(slug.encode()).hexdigest(), 16) % 7
    return (TODAY + timedelta(days=7 + off)).isoformat()


def build(l):
    slug = l["slug"]
    content = l["content"]
    row = la.audit_one(slug, l.get("topic", ""), l.get("level", ""),
                       l.get("next_review", ""), content)
    flags = row["flags"]
    actions = []

    if any(f.startswith("R3:") for f in flags):
        ptr = POINTERS.get(slug)
        assert ptr, f"no pointer mapped for {slug}"
        line = "'''SSOT/KB pointer:''' " + ptr
        tail = None
        for mm in THAI_TAIL.finditer(content):
            if "ไทย" in content[mm.end():mm.end() + 200]:
                tail = mm
                break
        if tail:
            content = content[:tail.start()] + line + "\n\n" + content[tail.start():]
        else:
            content = content.rstrip() + "\n\n" + line + "\n"
        actions.append("R3:pointer")

    body = {
        "topic": l["topic"],
        "level": l["level"],
        "source": (l.get("meta") or {}).get("source") or "chat",
        "content": content,
        "status": l.get("status") or (l.get("meta") or {}).get("status") or "open",
        "format": "wikitext",
        "from": "devin",
    }
    r1 = [f for f in flags if f.startswith("R1:")]
    if r1:
        body["next_review"] = stagger(slug)
        actions.append("R1:next_review=" + body["next_review"])

    thai = bool(re.search(r"[\u0e00-\u0e7f]", content))
    exempt = slug in EXEMPT or bool((l.get("meta") or {}).get("no_th"))
    if thai or exempt:
        body["no_th"] = True
    return slug, l["topic"], flags, actions, body


def main():
    only = set(sys.argv[1:])
    d = json.load(open("/tmp/lesson_list_content.json"))
    jobs = []
    for l in d["lessons"]:
        if only and l["slug"] not in only:
            continue
        row = la.audit_one(l["slug"], l.get("topic", ""), l.get("level", ""),
                           l.get("next_review", ""), l.get("content", ""))
        if not any(f.startswith(("R1:", "R3:", "R4:")) for f in row["flags"]):
            continue
        jobs.append(build(l))

    print(f"{len(jobs)} writes queued", flush=True)
    results = []

    def work(job):
        slug, topic, flags, actions, body = job
        t = time.time()
        try:
            r = post(body)
            return {"slug": slug, "topic": topic, "flags": flags,
                    "actions": actions, "ok": True,
                    "action": r.get("action"), "th": r.get("th"),
                    "wiki": (r.get("wiki") or {}).get("status"),
                    "mddb": (r.get("mddb") or {}).get("status"),
                    "message": r.get("message"),
                    "secs": round(time.time() - t, 1)}
        except Exception as e:  # noqa: BLE001
            return {"slug": slug, "topic": topic, "flags": flags,
                    "actions": actions, "ok": False, "error": str(e)[:400],
                    "secs": round(time.time() - t, 1)}

    workers = int(__import__("os").environ.get("POLISH_WORKERS", "2"))
    with ThreadPoolExecutor(max_workers=workers) as ex:
        for res in ex.map(work, jobs):
            results.append(res)
            print(("OK " if res["ok"] else "FAIL ") + res["slug"] +
                  " " + ",".join(res["actions"]) +
                  f" [{res['secs']}s]" +
                  ("" if res["ok"] else " " + res.get("error", "")),
                  flush=True)

    OUT.write_text(json.dumps(results, indent=1, ensure_ascii=False))
    bad = [r for r in results if not r["ok"] or r.get("action") != "updated"]
    print(f"done: {len(results)} writes, {len(bad)} problems -> {OUT}")
    for b in bad:
        print("  BAD:", json.dumps(b, ensure_ascii=False)[:300])


if __name__ == "__main__":
    main()
