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
import glob, json, os, sys
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import urlparse, parse_qs

# Reuse advisor logic (L0 + optional flag-gated LLM escalation) to avoid drift.
_HERE = Path(__file__).resolve()
_ROOT = _HERE.parent.parent.parent
import importlib.util as _ilu
_spec = _ilu.spec_from_file_location("kanban_triage_advice", _ROOT / "scripts/kanban-triage-advice.py")
_mod = _ilu.module_from_spec(_spec)
_spec.loader.exec_module(_mod)
load_card = _mod.load_card
triage_one = _mod.triage_one
CARDS = _mod.CARDS
try:
    import yaml
    _Y = getattr(yaml, "CSafeLoader", yaml.SafeLoader)
except Exception:
    yaml = None; _Y = None

class H(BaseHTTPRequestHandler):
    def _json(self, code, obj):
        b = json.dumps(obj).encode()
        self.send_response(code); self.send_header('Content-Type','application/json'); self.send_header('Content-Length',str(len(b))); self.end_headers(); self.wfile.write(b)
    def do_GET(self):
        u = urlparse(self.path); qs = parse_qs(u.query)
        llm_lane = os.environ.get('TRIAGE_LLM_LANE', '').strip() or None
        if llm_lane != 'flash-lite':
            llm_lane = None
        if u.path == '/health':
            return self._json(200, {"ok":True,"service":"triage-advice-door","read_only":True,
                                    "llm_lane": llm_lane, "llm_default":"off"})
        if u.path == '/triage':
            ref = (qs.get('ref') or [''])[0]
            d, _p = load_card(ref) if ref else (None, None)
            return self._json(200, triage_one(d, llm_lane=llm_lane) if d else {"ok":False,"error":"card not found","ref":ref})
        if u.path == '/triage/all':
            limit = int((qs.get('limit') or ['30'])[0])
            want_statuses = set(qs.get('status') or [])
            want_columns = set(qs.get('column') or [])
            if 'all_issues' in qs or 'issues' in qs:
                want_statuses = {'queued','failed','retry','needs_retry','blocked','error','stuck'}
            if not want_statuses and not want_columns and 'all_cards' not in qs:
                want_statuses = {'queued'}  # compat default
            out = []
            for p in sorted(glob.glob(str(CARDS / '*.yml'))):
                try: d = yaml.load(open(p, encoding='utf-8'), Loader=_Y) or {}
                except Exception: continue
                a = d.get('action') or {}
                st = a.get('status') if isinstance(a, dict) else None
                col = d.get('column')
                if want_columns and col not in want_columns:
                    continue
                if want_statuses and st not in want_statuses:
                    continue
                out.append(triage_one(d, llm_lane=llm_lane))
                if len(out) >= limit: break
            return self._json(200, {"ok":True,"count":len(out),"items":out,"llm_lane":llm_lane,
                                    "statuses":sorted(want_statuses) if want_statuses else "all",
                                    "columns":sorted(want_columns) if want_columns else "all"})
        return self._json(404, {"ok":False,"error":"not found"})
    def log_message(self, *a): pass

if __name__ == '__main__':
    host = os.environ.get('TRIAGE_ADVICE_BIND', '127.0.0.1')
    port = int(os.environ.get('TRIAGE_ADVICE_PORT', '8793'))
    print(f'triage-advice-door listening on http://{host}:{port}', flush=True)
    HTTPServer((host, port), H).serve_forever()
