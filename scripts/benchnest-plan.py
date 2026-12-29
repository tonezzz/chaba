#!/usr/bin/env python3
"""Match pending bench jobs to available resources (grind-loop planner).

Read-only. Emits a dispatch plan: run-now vs queued.

Usage:
  python3 scripts/benchnest-probe.py > /tmp/probe.json
  python3 scripts/benchnest-plan.py --probe /tmp/probe.json --jobs docs/bench/benchnest-jobs.example.json
"""
from __future__ import annotations
import argparse, json, time
from pathlib import Path

def load_json(p):
    return json.loads(Path(p).read_text(encoding='utf-8'))

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('--probe', required=True)
    ap.add_argument('--jobs', required=True, help='JSON list of jobs {id,lane,model,kind,min_toks_s,max_p50_s,command[]}')
    ap.add_argument('--min-toks', type=float, default=1.0)
    args=ap.parse_args()
    probe=load_json(args.probe)
    jobs=load_json(args.jobs)
    resources={r.get('url'):r for r in probe.get('resources',[])}
    plan=[]
    for j in jobs:
        res=resources.get(j.get('resource_url'))
        reason=None; action='queue'
        if not res or not res.get('ok'):
            reason='resource_unavailable'
        elif j.get('kind')=='ollama' and (res.get('probe_toks_per_s') or 0) < max(args.min_toks, j.get('min_toks_s') or 0):
            reason=f"slow_or_no_toks ({res.get('probe_toks_per_s')})"; action='queue-idle'
        else:
            action='run-now'; reason='ok'
        plan.append({"job":j.get('id'),"lane":j.get('lane'),"action":action,"reason":reason,"resource":j.get('resource_url')})
    print(json.dumps({"ok":True,"ts":time.strftime('%Y-%m-%dT%H:%M:%S%z'),"plan":plan}, indent=2))

if __name__=='__main__':
    main()
