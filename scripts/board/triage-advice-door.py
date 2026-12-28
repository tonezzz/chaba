#!/usr/bin/env python3
"""Read-only kanban triage advice door (advisory, no board mutation).

Serves deterministic L0 blocker classification for queued cards from the
local served checkout. Patterned after vi-skill-eval-door.py: small
stdlib HTTP server, tailnet bind is the auth boundary, read-only.

Endpoints:
  GET  /health
  GET  /triage?ref=OPS-3253
  GET  /triage/all?limit=30
"""
from __future__ import annotations
import glob, json, os, re
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import urlparse, parse_qs
try:
    import yaml
    _Y = getattr(yaml, "CSafeLoader", yaml.SafeLoader)
except Exception:
    yaml = None; _Y = None

ROOT = Path(__file__).resolve().parent.parent.parent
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
    "runner_drift": "advisory: wait for sync-runner-tools/self_update to converge runner-agent; do not re-queue",
    "retry_cap": "advisory: inspect last failure; manual re-arm only after fix; do not blind re-queue",
    "retry_backoff": "advisory: wait for backoff window; inspect failure before next claim",
    "unstaged_envelope": "advisory: draft/stage lane_envelope or pin executor=devin per card spec; do not blind re-queue",
    "launchd_mismatch": "advisory: route to Linux systemd runner or use executor=opencode/script on mac; do not blind re-queue",
    "ansible_gate": "advisory: set ansible:<playbook> or ansible:na <reason>; do not blind re-queue",
    "push_guard": "advisory: land on host with push creds or add required push label; do not blind re-queue",
    "provider_cooldown": "advisory: wait for devin lane cooldown; other providers may flow; do not blind re-queue",
    "host_overload": "advisory: wait for host load to clear; do not blind re-queue",
    "needs_human": "advisory: needs human triage; inspect card spec/comms",
}

def classify(comms):
    found = []
    for c in comms:
        t = c.get("text", "") if isinstance(c, dict) else str(c)
        for name, rx in RULES:
            if rx.search(t) and name not in found:
                found.append(name)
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
            return d
    return None

def triage_one(d):
    a = d.get("action") or {}
    comms = [c for c in (d.get("comms") or []) if isinstance(c, dict)][-10:]
    classes, primary, ev = classify(comms)
    return {"ok": True, "ref": d.get("ref"), "id": d.get("id"), "title": str(d.get("title",""))[:120],
            "action_status": (a.get("status") if isinstance(a, dict) else None),
            "blocker_classes": classes, "primary_actionable": primary,
            "recommended_action": ACTIONS[primary], "evidence": ev, "confidence": 0.9 if primary!="needs_human" else 0.4,
            "mutations_performed": []}

class H(BaseHTTPRequestHandler):
    def _json(self, code, obj):
        b = json.dumps(obj).encode()
        self.send_response(code); self.send_header('Content-Type','application/json'); self.send_header('Content-Length',str(len(b))); self.end_headers(); self.wfile.write(b)
    def do_GET(self):
        u = urlparse(self.path); qs = parse_qs(u.query)
        if u.path == '/health':
            return self._json(200, {"ok":True,"service":"triage-advice-door","read_only":True})
        if u.path == '/triage':
            ref = (qs.get('ref') or [''])[0]
            d = load_card(ref) if ref else None
            return self._json(200, triage_one(d) if d else {"ok":False,"error":"card not found","ref":ref})
        if u.path == '/triage/all':
            limit = int((qs.get('limit') or ['30'])[0])
            out = []
            for p in sorted(glob.glob(str(CARDS / '*.yml'))):
                try: d = yaml.load(open(p, encoding='utf-8'), Loader=_Y) or {}
                except Exception: continue
                a = d.get('action') or {}
                if isinstance(a, dict) and a.get('status') == 'queued':
                    out.append(triage_one(d))
                if len(out) >= limit: break
            return self._json(200, {"ok":True,"count":len(out),"items":out})
        return self._json(404, {"ok":False,"error":"not found"})
    def log_message(self, *a): pass

if __name__ == '__main__':
    host = os.environ.get('TRIAGE_ADVICE_BIND', '127.0.0.1')
    port = int(os.environ.get('TRIAGE_ADVICE_PORT', '8793'))
    print(f'triage-advice-door listening on http://{host}:{port}', flush=True)
    HTTPServer((host, port), H).serve_forever()
