#!/usr/bin/env python3
"""lesson-polish-run 2026-12-14 — apply R1/R3/R4 fixes via POST /lesson.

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
TODAY = date(2026, 12, 14)
OUT = Path(".dispatch-scratch/run-results-20261214-retry2.json")

sys.path.insert(0, "scripts")
import importlib.util
spec = importlib.util.spec_from_file_location("la", "scripts/lessons-audit.py")
la = importlib.util.module_from_spec(spec)
spec.loader.exec_module(la)

import yaml
EXEMPT = set((yaml.safe_load(open("scripts/lesson-thai-exceptions.yml")) or {})
             .get("exceptions", {}).keys())

POINTERS = {
    "lesson-0240c87356f6": "Phase-0 scorecard dossier docs/ssot/jobs/analysis/2026-12-12-vi-score-phase0.yml + run report docs/reports/2026-12-12-vi-score-phase0.md; card docs/ssot/kanban/cards/vi-quant-hybrid-stock-framework-phase-0-77135e.yml.",
    "lesson-16c2f20990c7": "series artifacts — score docs/ssot/jobs/analysis/2026-12-12-vi-score-phase0.yml, paper track docs/ssot/jobs/analysis/2026-12-13-vi-paper-phase3.yml + refresh job docs/ssot/jobs/analysis/2026-12-13-vi-paper-refresh-job.yml; backtest report docs/reports/vi-backtest-2026-12-13.md.",
    "lesson-1d506feb57ae": "full report docs/reports/vi-flags-backtest-2026-12-13.md (+ .json), script scripts/vi-flags-backtest.py, build record docs/ssot/jobs/trading/2026-12-13-vi-forensic-flags.yml.",
    "lesson-3650b42e0598": "full trap catalog docs/ssot/ssot.learning.exec-checkout-commit-traps-2026-12-12.yml.",
    "lesson-60d310cb399c": "machine assessment docs/reports/assessments/RCL.BK-2026-12-13.md; cyclical gate-leak fix parked as scorer v2 docs/ssot/jobs/trading/2026-12-13-vi-score-v2-cyclical-moat.yml; Phase-0 dossier docs/ssot/jobs/analysis/2026-12-12-vi-score-phase0.yml.",
    "lesson-75a4ddd97f3c": "research report docs/reports/vi-us-expansion-research-2026-12-13.md + job record docs/ssot/jobs/trading/2026-12-13-vi-us-expansion-research.yml; cards vi-us-expansion + settrade-email-ingestion-extract-tns-tra-d10bbc.",
    "lesson-78d24afdfcde": "verdict log docs/reports/assessments/index-2026-12-13.md (machine drafts + human verdicts); drafter spec docs/ssot/jobs/trading/2026-12-13-vi-assess-drafter.yml.",
    "lesson-8bc9909159ae": "full report docs/reports/vi-sector-decay-2026-12-13.md (+ .json), script scripts/vi-sector-decay.py.",
    "lesson-a45b8a2cc105": "landed as card gold-lab-jump-hazard + THB-leg card gold-jump-hazard-thb-leg (OPS-2340); daily job record docs/ssot/jobs/experiments/2026-12-13-gold-jump-hazard-daily.yml.",
    "lesson-b6ec783d361e": "Phase-0 calibration dossier docs/ssot/jobs/analysis/2026-12-12-vi-score-phase0.yml; framework card docs/ssot/kanban/cards/vi-quant-hybrid-stock-framework-phase-0-77135e.yml.",
    "lesson-c651996fa263": "incident records docs/ssot/jobs/infrastructure/2026-12-13-backup-file-tier-restore-proof.yml (restic-restore-drill fix) + docs/ssot/jobs/infrastructure/2026-12-13-backup-alerting-blind-spots.yml (dead-man watchdog).",
    "lesson-c80eed5c7f03": "Phase-0 calibration dossier docs/ssot/jobs/analysis/2026-12-12-vi-score-phase0.yml; assessment-drafter spec docs/ssot/jobs/trading/2026-12-13-vi-assess-drafter.yml.",
    "lesson-c8f82d1aa297": "task spec ncm-code-blocks/devjev/devjev.spec.yml (code-block-assemble family) + preregistration ncm-code-blocks/devjev/preregistration-p0-p1.md.",
    "lesson-c9d25c8428cf": "reports docs/reports/vi-div-decomp-2026-12-13.md + docs/reports/vi-mom-interact-2026-12-13.md, scripts scripts/vi-div-decomp.py + scripts/vi-mom-interact.py.",
    "lesson-ce930cae6672": "full report docs/reports/vi-flags-divstudy-2026-12-13.md (+ .json), script scripts/vi-flags-divstudy.py — closes the forensic-flags arc (returns study docs/reports/vi-flags-backtest-2026-12-13.md).",
    "lesson-d255a08f789f": "system of record docs/reports/vi-backtest-2026-12-13.md; live-track job docs docs/ssot/jobs/analysis/2026-12-13-vi-paper-phase3.yml + docs/ssot/jobs/analysis/2026-12-13-vi-paper-refresh-job.yml.",
    "lesson-db7a89c35dfb": "arc records — Phase-0 docs/ssot/jobs/analysis/2026-12-12-vi-score-phase0.yml, Phase-2 card vi-quant-phase-2-walk-forward-backtest-o-d89943, Phase-3 docs/ssot/jobs/analysis/2026-12-13-vi-paper-phase3.yml + refresh docs/ssot/jobs/analysis/2026-12-13-vi-paper-refresh-job.yml; backtest report docs/reports/vi-backtest-2026-12-13.md.",
    "lesson-e00f5188f1fd": "verdict of record docs/reports/assessments/TOA.BK-2026-12-13.md (first human-verdict calibration entry; index docs/reports/assessments/index-2026-12-13.md).",
    "lesson-f3ddd6810afb": "canonical artifacts — backtest docs/reports/vi-backtest-2026-12-13.md, paper track docs/ssot/jobs/analysis/2026-12-13-vi-paper-phase3.yml, assessments index docs/reports/assessments/index-2026-12-13.md.",
}

THAI_TAIL = re.compile(r"(?m)^----\s*$")
DONE = {"lesson-0123c7195a0e"}  # verified round-trip already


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
    flags = []
    row = la.audit_one(slug, l.get("topic", ""), l.get("level", ""),
                       l.get("next_review", ""), content)
    flags = row["flags"]
    actions = []

    if any(f.startswith("R3:") for f in flags):
        ptr = POINTERS.get(slug)
        assert ptr, f"no pointer mapped for {slug}"
        line = "'''SSOT/KB pointer:''' " + ptr
        m = THAI_TAIL.search(content)
        # only treat ---- as the Thai tail when === ไทย === follows nearby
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
    # thai-free non-exempt: omit no_th -> door's LiteLLM Thai leg runs
    return slug, l["topic"], flags, actions, body


def main():
    only = set(sys.argv[1:])
    d = json.load(open("/tmp/lesson_list_content.json"))
    jobs = []
    for l in d["lessons"]:
        if l["slug"] in DONE:
            continue
        row = la.audit_one(l["slug"], l.get("topic", ""), l.get("level", ""),
                           l.get("next_review", ""), l.get("content", ""))
        if not any(f.startswith(("R1:", "R3:", "R4:")) for f in row["flags"]):
            continue
        if only and l["slug"] not in only:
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

    with ThreadPoolExecutor(max_workers=1) as ex:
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
