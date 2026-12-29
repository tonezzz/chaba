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
RULES = [
    ("runner_drift", re.compile(r"runner-agent drifted", re.I)),
    ("retry_cap", re.compile(r"retry cap:", re.I)),
    ("retry_backoff", re.compile(r"retry backoff", re.I)),
    ("unstaged_envelope", re.compile(r"lane_envelope is not staged", re.I)),
    ("launchd_mismatch", re.compile(r"executor=devin declared but this runner is launchd", re.I)),
    ("ansible_gate", re.compile(r"ansible-first gate", re.I)),
    ("push_guard", re.compile(r"push guard:", re.I)),
    ("provider_cooldown", re.compile(r"provider rate-limited", re.I)),
    ("host_overload", re.compile(r"host overloaded", re.I)),
]
PRIORITY = [r[0] for r in RULES]
ACTIONS = {
    "runner_drift": "Advisory: converge/sync runner-agent tools (self_update); do not re-queue",
    "retry_cap": "Advisory: manual review; do not re-queue (retry cap reached)",
    "retry_backoff": "Advisory: wait for backoff window before next claim",
    "unstaged_envelope": "Advisory: inspect envelope for executor=devin (manual); do not re-queue",
    "launchd_mismatch": "Advisory: inspect runner/executor mismatch (linux systemd vs launchd); do not re-queue",
    "ansible_gate": "Advisory: provide ansible: disposition (manual review)",
    "push_guard": "Advisory: fix push creds/label then manual review",
    "provider_cooldown": "Advisory: wait for provider cooldown/rate-limit to clear",
    "host_overload": "Advisory: wait for load to drop; do not re-queue",
    "needs_human": "Advisory: manual human review required",
}

def classify(comms):
    # scan newest-first for the most recent specific actionable blocker
    found = []
    for c in comms:
        t = c.get("text", "") if isinstance(c, dict) else str(c)
        for name, rx in RULES:
            if rx.search(t) and name not in found:
                found.append(name)
    # prefer the most recent specific blocker (newest-first) over host_overload
    primary = "needs_human"
    for c in reversed(comms):
        t = c.get("text", "") if isinstance(c, dict) else str(c)
        for name, rx in RULES:
            if name != "host_overload" and rx.search(t):
                primary = name
                break
        if primary != "needs_human":
            break
    if primary == "needs_human":
        primary = next((c for c in PRIORITY if c in found), "needs_human")
    ev = []
    for c in reversed(comms):
        t = str(c.get("text","")) if isinstance(c, dict) else str(c)
        if primary != "needs_human" and any(n==primary and rx.search(t) for n,rx in RULES):
            ev.append(t[:180])
        if len(ev) >= 2: break
    return found or ["needs_human"], primary, ev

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
Allowed blocker_classes: runner_drift,retry_cap,retry_backoff,unstaged_envelope,launchd_mismatch,ansible_gate,push_guard,provider_cooldown,host_overload,needs_human
primary_actionable priority: runner_drift>retry_cap>retry_backoff>unstaged_envelope>launchd_mismatch>ansible_gate>push_guard>provider_cooldown>host_overload>needs_human.
Host overload is transient; do not let it mask a specific fixable blocker.
recommended_action MUST start with "Advisory:" and be safe. NEVER suggest re-queue/requeue, force dispatch, hold the card, stage envelope, queue it, or set ansible=.
Use class-matched actions: runner_drift="Advisory: converge/sync runner-agent tools (self_update)"; retry_cap="Advisory: manual review; do not re-queue (retry cap reached)"; retry_backoff="Advisory: wait for backoff window before next claim"; unstaged_envelope="Advisory: inspect envelope for executor=devin (manual)"; launchd_mismatch="Advisory: inspect runner/executor mismatch (linux systemd vs launchd)"; ansible_gate="Advisory: provide ansible: disposition (manual review)"; push_guard="Advisory: fix push creds/label then manual review"; provider_cooldown="Advisory: wait for provider cooldown/rate-limit to clear"; host_overload="Advisory: wait for load to drop; do not re-queue"; needs_human="Advisory: manual human review required".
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

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("ref", nargs="?")
    ap.add_argument("--all-queued", action="store_true")
    ap.add_argument("--limit", type=int, default=30)
    ap.add_argument("--llm", default=os.environ.get("TRIAGE_LLM_LANE",""),
                    help="Optional advisory LLM lane (flash-lite). Default off. Fallback to L0 on any error.")
    args = ap.parse_args()
    llm_lane = (args.llm or "").strip() or None
    if llm_lane and llm_lane != "flash-lite":
        print(json.dumps({"ok":False,"error":"unsupported llm lane","allowed":["flash-lite"]})); sys.exit(2)
    if args.all_queued:
        out = []
        for p in sorted(glob.glob(str(CARDS / "*.yml"))):
            try:
                d = yaml.load(open(p, encoding="utf-8"), Loader=_Y) or {}
            except Exception:
                continue
            a = d.get("action") or {}
            if isinstance(a, dict) and a.get("status") == "queued":
                out.append(triage_one(d, llm_lane=llm_lane))
            if len(out) >= args.limit: break
        print(json.dumps({"ok":True,"count":len(out),"items":out,"llm_lane":llm_lane}, indent=2))
        return
    if not args.ref:
        ap.error("ref or --all-queued required")
    d, p = load_card(args.ref)
    if not d:
        print(json.dumps({"ok":False,"error":"card not found","ref":args.ref})); sys.exit(1)
    print(json.dumps(triage_one(d, llm_lane=llm_lane), indent=2))

if __name__ == "__main__":
    main()
