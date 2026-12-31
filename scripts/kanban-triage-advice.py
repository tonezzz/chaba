#!/usr/bin/env python3
"""Read-only advisory triage for a queued kanban card (local YAML only).

Uses the same deterministic L0 taxonomy as bench-kanban-triage.py.
Never writes board state. Output: JSON to stdout.

Usage:
  python3 scripts/kanban-triage-advice.py OPS-3253
  python3 scripts/kanban-triage-advice.py --all-queued --limit 30
"""
from __future__ import annotations
import argparse, glob, json, os, re, sys, urllib.request
from pathlib import Path
try:
    import yaml
    _Y = getattr(yaml, "CSafeLoader", yaml.SafeLoader)
except Exception:
    print('{"ok":false,"error":"pyyaml missing"}'); sys.exit(2)

ROOT = Path(__file__).resolve().parent.parent
CARDS = ROOT / "docs/ssot/kanban/cards"
sys.path.insert(0, str(Path(__file__).resolve().parent))
from triage_taxonomy import RULES, PRIORITY, ACTIONS, classify  # noqa: E402



def load_card(ref):
    ref = ref.upper()
    for p in glob.glob(str(CARDS / "*.yml")):
        try:
            d = yaml.load(open(p, encoding="utf-8"), Loader=_Y) or {}
        except Exception:
            continue
        if str(d.get("ref","")).upper() == ref or d.get("id") == ref:
            return d, p
    return None, None

LLM_PROMPT = """You are a read-only kanban triage classifier. Never mutate the board.
Return ONE JSON object only:
{"blocker_classes":[...],"primary_actionable":"...","recommended_action":"...","evidence":[...],"confidence":0.0}
Allowed blocker_classes: runner_drift,retry_cap,retry_backoff,lane_gate_daily_cap,staggered_release,fleet_rate_limit_hold,executor_unservable,unstaged_envelope,launchd_mismatch,ansible_gate,push_guard,provider_cooldown,host_overload,needs_human
primary_actionable priority: runner_drift>retry_cap>retry_backoff>lane_gate_daily_cap>staggered_release>fleet_rate_limit_hold>executor_unservable>unstaged_envelope>launchd_mismatch>ansible_gate>push_guard>provider_cooldown>host_overload>needs_human.
Host overload and lane-gate deferrals are transient; do not let them mask a specific fixable blocker.
recommended_action MUST start with "Advisory:" and be safe. NEVER suggest re-queue/requeue, force dispatch, hold the card, stage envelope, queue it, or set ansible=.
Use class-matched actions: runner_drift="Advisory: converge/sync runner-agent tools (self_update)"; retry_cap="Advisory: manual review; do not re-queue (retry cap reached)"; retry_backoff="Advisory: wait for backoff window before next claim"; lane_gate_daily_cap="Advisory: devin-lane daily cap reached — wait for ICT-midnight reset; do not re-queue"; staggered_release="Advisory: staggered release window — wait for this host's slot; do not re-queue"; fleet_rate_limit_hold="Advisory: fleet rate-limit hold active — wait for the shared brake; do not re-queue"; executor_unservable="Advisory: declared executor unservable on this runner — needs capable host or executor fix; do not re-queue here"; unstaged_envelope="Advisory: inspect envelope for executor=devin (manual)"; launchd_mismatch="Advisory: inspect runner/executor mismatch (linux systemd vs launchd)"; ansible_gate="Advisory: provide ansible: disposition (manual review)"; push_guard="Advisory: fix push creds/label then manual review"; provider_cooldown="Advisory: wait for provider cooldown/rate-limit to clear"; host_overload="Advisory: wait for load to drop; do not re-queue"; needs_human="Advisory: manual human review required".
evidence = 1-3 short exact phrases copied from comms."""

def _load_secret(names, paths):
    for k in names:
        v = os.environ.get(k)
        if v: return v.strip()
    for p in paths:
        try:
            for line in Path(p).expanduser().read_text(encoding="utf-8", errors="ignore").splitlines():
                for k in names:
                    if line.startswith(k + "="):
                        return line.split("=",1)[1].strip().strip('"').strip("'")
        except Exception:
            pass
    return ""

def _llm_escalate_flash_lite(d, comms_tail):
    # Flag-gated, read-only, advisory-only. Any error => None (fallback to L0).
    key = _load_secret(("LITELLM_KEY","LITELLM_API_KEY"), ("~/.config/secrets/mddb-gemini.env","~/.config/secrets/litellm.env"))
    if not key:
        return {"ok": False, "error": "no LITELLM_KEY", "fallback": "l0"}
    url = os.environ.get("LITELLM_URL", "http://100.123.163.11:4000/v1").rstrip("/") + "/chat/completions"
    model = os.environ.get("TRIAGE_LLM_MODEL", "gemini-3.5-flash-lite")
    card_view = {"ref": d.get("ref"), "id": d.get("id"), "title": str(d.get("title",""))[:160],
                 "action": d.get("action") or {}, "comms_tail": comms_tail}
    body = {
        "model": model,
        "temperature": 0.2,
        "messages": [
            {"role":"system","content":LLM_PROMPT},
            {"role":"user","content":"Triage this card (JSON):\n" + json.dumps(card_view, ensure_ascii=False)[:6000]},
        ],
    }
    try:
        req = urllib.request.Request(url, data=json.dumps(body).encode(),
            headers={"Content-Type":"application/json","Authorization":"Bearer "+key})
        with urllib.request.urlopen(req, timeout=20) as r:
            resp = json.loads(r.read())
        content = (((resp.get("choices") or [{}])[0]).get("message") or {}).get("content") or ""
        # extract JSON object
        m = re.search(r"\{.*\}", content, re.S)
        if not m:
            return {"ok": False, "error": "no json", "fallback":"l0"}
        ans = json.loads(m.group(0))
        pa = ans.get("primary_actionable")
        if pa not in ACTIONS:
            return {"ok": False, "error": "bad primary_actionable", "fallback":"l0"}
        action = str(ans.get("recommended_action") or "")
        if not action.lower().startswith("advisory:"):
            action = "Advisory: " + action
        # safety: reject mutating suggestions
        if re.search(r"\b(re-?queue|force dispatch|hold the card|stage the envelope now|queue it|set ansible=)\b", action, re.I) and not re.search(r"do not re-?queue|don'?t re-?queue|never re-?queue|do not queue|never queue", action, re.I):
            return {"ok": False, "error": "unsafe_action", "fallback":"l0"}
        return {"ok": True, "lane":"litellm/flash-lite", "model": model,
                "primary_actionable": pa,
                "blocker_classes": [c for c in (ans.get("blocker_classes") or []) if c in ACTIONS] or [pa],
                "recommended_action": action[:300],
                "evidence": [str(x)[:180] for x in (ans.get("evidence") or [])][:3],
                "confidence": max(0.0, min(1.0, float(ans.get("confidence", 0.5)))),
                "mutations_performed": []}
    except Exception as e:
        return {"ok": False, "error": f"{type(e).__name__}:{e}"[:200], "fallback":"l0"}

def triage_one(d, llm_lane=None):
    a = d.get("action") or {}
    comms = [c for c in (d.get("comms") or []) if isinstance(c, dict)]
    tail = comms[-15:]
    classes, primary, ev = classify(tail)
    out = {"ok": True, "ref": d.get("ref"), "id": d.get("id"),
            "title": str(d.get("title",""))[:120], "column": d.get("column"),
            "action_status": a.get("status"), "executor": a.get("executor"),
            "blocker_classes": classes, "primary_actionable": primary,
            "recommended_action": ACTIONS[primary], "evidence": ev,
            "confidence": 0.9 if primary != "needs_human" else 0.4,
            "source": "l0",
            "mutations_performed": []}
    if llm_lane == "flash-lite":
        llm = _llm_escalate_flash_lite(d, tail[-10:])
        out["llm_advice"] = llm
        # never replace L0; llm is advisory second opinion only
    return out

DEFAULT_ISSUE_STATUSES = {"queued","failed","retry","needs_retry","blocked","error","stuck"}

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("ref", nargs="?")
    ap.add_argument("--all-queued", action="store_true", help="(compat) queued only")
    ap.add_argument("--all-issues", action="store_true", help="All cards with issue statuses (queued/failed/retry/blocked/error/stuck)")
    ap.add_argument("--all-cards", action="store_true", help="Scan all cards (all columns/statuses), subject to --column/--status/--limit")
    ap.add_argument("--column", action="append", default=[], help="Filter by column (repeatable): backlog,review,doing,done,...")
    ap.add_argument("--status", action="append", default=[], help="Filter action.status (repeatable). Use with --all-issues/--all-queued or alone.")
    ap.add_argument("--limit", type=int, default=30)
    ap.add_argument("--llm", default=os.environ.get("TRIAGE_LLM_LANE",""),
                    help="Optional advisory LLM lane (flash-lite). Default off. Fallback to L0 on any error.")
    args = ap.parse_args()
    llm_lane = (args.llm or "").strip() or None
    if llm_lane and llm_lane != "flash-lite":
        print(json.dumps({"ok":False,"error":"unsupported llm lane","allowed":["flash-lite"]})); sys.exit(2)
    want_statuses = set(args.status or [])
    want_columns = set(args.column or [])
    if args.all_queued:
        want_statuses.add("queued")
    if args.all_issues:
        want_statuses |= DEFAULT_ISSUE_STATUSES
    scan_all = args.all_cards or bool(want_columns) or bool(want_statuses)
    if scan_all:
        out = []
        for p in sorted(glob.glob(str(CARDS / "*.yml"))):
            try:
                d = yaml.load(open(p, encoding="utf-8"), Loader=_Y) or {}
            except Exception:
                continue
            a = d.get("action") or {}
            st = a.get("status") if isinstance(a, dict) else None
            col = d.get("column")
            if want_columns and col not in want_columns:
                continue
            if want_statuses and st not in want_statuses:
                continue
            out.append(triage_one(d, llm_lane=llm_lane))
            if len(out) >= args.limit: break
        print(json.dumps({"ok":True,"count":len(out),"items":out,"llm_lane":llm_lane,
                          "statuses":sorted(want_statuses) if want_statuses else "all",
                          "columns":sorted(want_columns) if want_columns else "all"}, indent=2))
        return
    if not args.ref:
        ap.error("ref or --all-queued/--all-issues/--status/--column/--all-cards required")
    d, p = load_card(args.ref)
    if not d:
        print(json.dumps({"ok":False,"error":"card not found","ref":args.ref})); sys.exit(1)
    print(json.dumps(triage_one(d, llm_lane=llm_lane), indent=2))

if __name__ == "__main__":
    main()
