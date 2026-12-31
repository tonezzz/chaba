#!/usr/bin/env python3
"""memory-access-probe.py — unified daily memory-access test (card
memory-access-probe / MEM-3229, Tony ask 2026-12-24).

One entry point over every memory plane, in two tiers:

  quick (default, ~30-60s, zero LLM cost):
    1. structural   — context.md exists/fresh/size, memory-report.json
                      clean, chaba-render-memory.timer active
    2. ablation     — recall-ablation.py over a pinned ~10-case subset
                      of recall-golden.yml (temp --golden file), arms
                      L0/L1/L2/D hit rates + per-case hits
    3. canary       — recall-canary.py --top 3 over the 12 known-answer
                      bank questions (real vector-search path)

  full (--full):   whole 31-case golden ablation + canary --top 5.
                   The weekly/monthly jobs (ablation, judge, scenario
                   memory suite) are unchanged — this is the daily
                   fast signal between them.

Regression = a case that hit last run now misses (per-case diff) or a
canary that passed now misses. Findings land in
~/.local/share/chaba/memory-access/memory-access-<date>.{json,md} plus
state.json (baseline). Exit 0 on completed run — measurement, not a
gate (docs/kb/timer-expectations.md); the job's emit_run + report are
the signal. Stdlib + pyyaml + the two existing probe scripts.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[2]
GOLDEN = REPO / "docs/ssot/chaba/recall-golden.yml"
MEMORY_YML = REPO / "docs/ssot/chaba/ssot.chaba.memory.yml"
ABLATION = REPO / "scripts/chaba/recall-ablation.py"
CANARY = REPO / "scripts/ada/recall-canary.py"
CHABA_DIR = Path.home() / ".local/share/chaba"
OUT_DIR = CHABA_DIR / "memory-access"
STATE = OUT_DIR / "state.json"

# Pinned quick-tier subset of recall-golden.yml — stratified across
# domains, both tune/heldout splits, and 2 of the 5 unanswerable cases
# (false-confidence check). Keep stable: diffs compare run-over-run.
QUICK_IDS = [
    "deploy-lock",          # home-assistant / tune
    "release-soak",         # kanban / tune
    "host-tailscale-address",  # infra / tune
    "fleet-secrets",        # security / heldout
    "memory-layers",        # chaba / tune
    "ollama-port",          # models / heldout
    "board-api-port",       # board / tune
    "telemetry-retention",  # infra / heldout
    "noanswer-passport",    # unanswerable / tune
    "noanswer-gym",         # unanswerable / heldout
]


def sh(cmd: list[str], timeout: int = 120) -> tuple[int, str]:
    try:
        p = subprocess.run(cmd, capture_output=True, text=True,
                           timeout=timeout)
        return p.returncode, (p.stdout or "") + (p.stderr or "")
    except (OSError, subprocess.TimeoutExpired) as e:
        return 99, str(e)


# ------------------------------------------------------------------ checks

def structural() -> dict:
    """Lightweight mirror of memory-verify.yml's key asserts."""
    out = {"context": {}, "report": {}, "timer": {}}
    ctx = CHABA_DIR / "context.md"
    rep = CHABA_DIR / "memory-report.json"
    now = dt.datetime.now().timestamp()
    for key, path in (("context", ctx), ("report", rep)):
        try:
            st = path.stat()
            out[key] = {"exists": True,
                        "age_s": int(now - st.st_mtime),
                        "chars": st.st_size}
        except OSError:
            out[key] = {"exists": False}
    # hard limit from the memory SSOT (devin profile)
    hard = 20000
    try:
        cfg = yaml.safe_load(MEMORY_YML.read_text())
        hard = int(((cfg.get("render", {}).get("profiles", {})
                     .get("devin", {}).get("limits", {}) or {})
                    .get("hard") or hard))
    except Exception:
        pass
    out["hard_limit"] = hard
    rc, txt = sh(["systemctl", "--user", "is-active",
                  "chaba-render-memory.timer"], timeout=15)
    out["timer"] = {"active": txt.strip() == "active", "state": txt.strip()}
    # render-memory runs --if-stale every 15min: outputs only advance
    # when inputs change, so file mtime alone is NOT a freshness signal
    # (quiet inputs -> legitimately old file -> false STALE, seen
    # 2026-12-24). Real staleness = the render pipeline itself is
    # behind: timer inactive, last service run failed, or no run in
    # >45min (3 missed cycles of margin on the 15min cadence).
    rc2, props = sh(["systemctl", "--user", "show",
                     "chaba-render-memory.service",
                     "-p", "Result", "-p", "ExecMainStartTimestamp",
                     "--timestamp=unix"], timeout=15)
    svc = {}
    for line in props.splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            svc[k.strip()] = v.strip()
    out["render_service"] = svc
    try:
        svc_age = now - float(svc.get("ExecMainStartTimestamp", "@0")[1:])
    except (ValueError, IndexError):
        svc_age = float("inf")
    pipeline_fresh = (out["timer"]["active"]
                      and svc.get("Result") == "success"
                      and svc_age < 45 * 60)
    out["pipeline_fresh"] = pipeline_fresh
    if out["context"].get("exists"):
        out["context"]["over_hard"] = out["context"]["chars"] > hard
        out["context"]["stale"] = not pipeline_fresh
    rep_ok = False
    if out["report"].get("exists"):
        try:
            r = json.loads(rep.read_text())
            errs = r.get("errors") or []
            out["report"]["errors"] = errs[:5]
            rep_ok = not errs
        except (OSError, ValueError) as e:
            out["report"]["parse_error"] = str(e)[:120]
    out["report"]["clean"] = rep_ok if out["report"].get("exists") else False
    return out


# ------------------------------------------------------------------ probes

def run_ablation(ids: list[str] | None, tag: str) -> dict:
    """Run recall-ablation over the golden set (or a pinned subset)."""
    tmp = Path(tempfile.mkdtemp(prefix="maprobe-"))
    golden_path = GOLDEN
    if ids is not None:
        doc = yaml.safe_load(GOLDEN.read_text())
        doc["cases"] = [c for c in doc.get("cases", [])
                        if c.get("id") in set(ids)]
        golden_path = tmp / "golden-subset.yml"
        golden_path.write_text(yaml.safe_dump(doc, allow_unicode=True))
    out_json = tmp / "ablation.json"
    rc, log = sh([sys.executable, str(ABLATION),
                  "--golden", str(golden_path),
                  "--json", str(out_json)], timeout=600)
    if rc != 0 or not out_json.exists():
        return {"error": f"ablation rc={rc}: {log[-300:]}"}
    return json.loads(out_json.read_text())


def run_canary(top: int) -> dict:
    tmp = Path(tempfile.mkdtemp(prefix="maprobe-")) / "canary.json"
    rc, log = sh([sys.executable, str(CANARY), "--top", str(top),
                  "--json", str(tmp)], timeout=300)
    if not tmp.exists():
        return {"error": f"canary rc={rc}: {log[-300:]}"}
    return json.loads(tmp.read_text())


# ------------------------------------------------------------------ diff

def case_hits(ablation: dict) -> dict[str, dict[str, bool]]:
    """case_id -> {arm: hit} for answerable cases."""
    out = {}
    for c in ablation.get("cases", []):
        arms = {a: bool(v.get("hit"))
                for a, v in (c.get("arms") or {}).items()}
        out[c.get("id", "?")] = arms
    return out


def diff_regressions(cur_cases: dict, prev_cases: dict) -> list[str]:
    regs = []
    for cid, arms in cur_cases.items():
        prev = prev_cases.get(cid)
        if not prev:
            continue
        for arm, hit in arms.items():
            if hit is False and prev.get(arm) is True:
                regs.append(f"{cid}/{arm}: hit -> miss")
    return regs


def canary_misses(canary: dict) -> list[str]:
    return [r["q"] for r in canary.get("results", []) if not r.get("ok")]


# ------------------------------------------------------------------ report

# ------------------------------------------------------------- inbox emit

def emit_inbox_signals(board_api: str, res: dict) -> int:
    """Probe -> iteration-loop bridge (card memory-access-probe-emit-inbox,
    MEM-3888; same contract as bench-kanban-triage --emit-inbox, OPS-3866).

    Silent on healthy runs (no-heartbeat noise policy). POSTs a
    focus-inbox entry via board-api /inbox only on anomalies, so the
    production-line COLLECT phase picks them up as work items:

      - any regression (hit->miss / canary pass->miss)  -> high
      - structural failures (context missing/oversize/stale,
        memory-report errors, render timer/service down) -> medium
      - ablation or canary probe error                  -> medium

    Never raises — a bridge failure must not fail the probe."""
    signals = []
    regs = res.get("regressions") or []
    if regs:
        signals.append(("high", "memory-probe-regression",
            f"memory-access-probe {res.get('tier')} {res.get('date')}: "
            f"{len(regs)} regression(s) vs state.json baseline — "
            + "; ".join(regs[:8])
            + ". Report: ~/.local/share/chaba/memory-access/"
              f"memory-access-{res.get('date')}.md on tony_dell."))
    st = res.get("structural") or {}
    ctx = st.get("context") or {}
    rep = st.get("report") or {}
    tmr = st.get("timer") or {}
    svc = st.get("render_service") or {}
    problems = []
    if not ctx.get("exists", True):
        problems.append("context.md missing")
    elif ctx.get("over_hard"):
        problems.append(f"context.md {ctx.get('chars')} chars > hard "
                        f"{st.get('hard_limit')}")
    elif ctx.get("stale"):
        problems.append("context.md pipeline stale (render timer "
                        "inactive/service failed/no run >45min)")
    if rep.get("exists") and not rep.get("clean"):
        problems.append("memory-report errors: "
                        + ",".join(map(str, (rep.get("errors") or [])[:3])))
    elif rep.get("exists") is False:
        problems.append("memory-report.json missing")
    if rep.get("parse_error"):
        problems.append(f"memory-report parse error: {rep['parse_error']}")
    if tmr and not tmr.get("active"):
        problems.append(f"chaba-render-memory.timer {tmr.get('state')}")
    elif svc and svc.get("Result") not in (None, "success"):
        problems.append(f"render-memory.service Result={svc.get('Result')}")
    if problems:
        signals.append(("medium", "memory-probe-structural",
            "memory-access-probe structural: " + "; ".join(problems)
            + f" ({res.get('date')})."))
    ab = res.get("ablation") or {}
    ca = res.get("canary") or {}
    errs = []
    if ab.get("error"):
        errs.append(f"ablation: {str(ab['error'])[:160]}")
    if ca.get("error"):
        errs.append(f"canary: {str(ca['error'])[:160]}")
    if errs:
        signals.append(("medium", "memory-probe-error",
            "memory-access-probe probe errors: " + " | ".join(errs)
            + f" ({res.get('date')})."))
    if not signals:
        return 0
    url = board_api.rstrip("/") + "/inbox"
    sent = 0
    for pri, label, text in signals:
        body = json.dumps({"label": label, "text": text, "priority": pri,
                           "tags": ["memory", "memory-access-probe"],
                           "session": "memory-access-probe",
                           "owner": "tony"}).encode()
        req = urllib.request.Request(
            url, data=body, headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                r.read()
            sent += 1
            print(f"inbox signal filed: {label} ({pri})")
        except Exception as e:
            print(f"inbox signal FAILED ({label}): {e}")
    return sent


def render_md(res: dict) -> str:
    s = res["structural"]
    ab = res.get("ablation") or {}
    ca = res.get("canary") or {}
    L = [f"# Memory access probe — {res['date']} ({res['tier']})", ""]
    L.append("## Structural")
    c = s.get("context", {})
    L.append(f"- context.md: {'missing' if not c.get('exists') else f'{c.get('chars')} chars, {c.get('age_s',0)//60}min old' + (' OVER HARD' if c.get('over_hard') else '') + (' STALE' if c.get('stale') else '')}")
    r = s.get("report", {})
    L.append(f"- memory-report.json: {'missing' if not r.get('exists') else ('clean' if r.get('clean') else 'ERRORS: ' + ','.join(map(str, r.get('errors', [])[:3])))}")
    t = s.get("timer", {})
    L.append(f"- render timer: {t.get('state','?')}")
    L.append("")
    arms = (ab.get("summary", {}) or {}).get("arms", {})
    if arms:
        L.append("## Ablation (subset) — recall@1 by arm")
        L.append("| arm | recall@1 | recall@5 | n |")
        L.append("|---|---|---|---|")
        for a in sorted(arms):
            m = arms[a]
            L.append(f"| {a} | {m.get('recall_at_1','—')} | "
                     f"{m.get('recall_at_5','—')} | {m.get('n','—')} |")
        L.append("")
    if ca.get("total") is not None:
        L.append(f"## Bank canary — {ca.get('pass')}/{ca.get('total')} pass "
                 f"(top-{ca.get('top')})")
        for m in ca.get("_misses", []):
            L.append(f"- MISS: {m}")
        L.append("")
    if res.get("regressions"):
        L.append("## Regressions vs previous run")
        for g in res["regressions"]:
            L.append(f"- {g}")
        L.append("")
    L.append(f"<{res['date']} · probe MEM-3229>")
    return "\n".join(L)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--full", action="store_true",
                    help="whole golden set + canary top-5")
    ap.add_argument("--no-canary", action="store_true")
    ap.add_argument("--emit-inbox", action="store_true",
                    help="MEM-3888: POST anomaly signals to board-api "
                         "/inbox (regressions, structural failures, "
                         "probe errors). Silent on healthy runs.")
    ap.add_argument("--board-api", default=os.environ.get(
        "BOARD_API", "http://127.0.0.1:8787"),
        help="board-api base URL for --emit-inbox")
    args = ap.parse_args()

    today = dt.date.today().isoformat()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    state = {}
    try:
        state = json.loads(STATE.read_text())
    except (OSError, ValueError):
        pass

    res = {"date": today, "tier": "full" if args.full else "quick",
           "ran_at": dt.datetime.now().isoformat(timespec="seconds")}

    res["structural"] = structural()

    ids = None if args.full else QUICK_IDS
    ab = run_ablation(ids, "quick" if not args.full else "full")
    res["ablation"] = {"error": ab["error"]} if "error" in ab else {
        "summary": ab.get("summary"), "n_cases": len(ab.get("cases", []))}
    cur_cases = case_hits(ab) if "cases" in ab else {}

    if not args.no_canary:
        ca = run_canary(5 if args.full else 3)
        if "error" not in ca:
            ca["_misses"] = canary_misses(ca)
        res["canary"] = ca
    else:
        res["canary"] = {"skipped": True}

    prev_cases = state.get("case_hits") or {}
    res["regressions"] = diff_regressions(cur_cases, prev_cases)
    prev_canary = set(state.get("canary_pass") or [])
    cur_pass = {r["q"] for r in (res.get("canary", {})
                                 .get("results", []) or [])
                if r.get("ok")}
    cur_all = {r["q"] for r in (res.get("canary", {})
                                .get("results", []) or [])}
    for q in sorted(prev_canary - cur_pass):
        if q in cur_all:
            res["regressions"].append(f"canary: '{q[:60]}' pass -> miss")

    # persist
    (OUT_DIR / f"memory-access-{today}.json").write_text(
        json.dumps(res, indent=1, ensure_ascii=False))
    (OUT_DIR / f"memory-access-{today}.md").write_text(render_md(res))
    state.update({"case_hits": cur_cases,
                  "canary_pass": sorted(cur_pass),
                  "last_run": res["ran_at"]})
    STATE.write_text(json.dumps(state, indent=1, ensure_ascii=False))

    if args.emit_inbox:
        emit_inbox_signals(args.board_api, res)

    # console summary
    arms = ((res["ablation"].get("summary") or {}).get("arms") or {})
    arm_s = " ".join(f"{a}:r@1={m.get('recall_at_1','—')}"
                     for a, m in sorted(arms.items()))
    ca = res.get("canary", {})
    print(f"memory-access-probe {res['tier']} {today}: "
          f"structural={'ok' if not res['structural'].get('context',{}).get('over_hard') else 'CHECK'} "
          f"ablation[{res['ablation'].get('n_cases','err')}] {arm_s} "
          f"canary {ca.get('pass','-')}/{ca.get('total','-')} "
          f"regressions={len(res['regressions'])}")
    for g in res["regressions"][:10]:
        print(f"  REGRESSION {g}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
