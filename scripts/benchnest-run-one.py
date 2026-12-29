#!/usr/bin/env python3
"""Run one planned BenchNest job (grind-loop actuator).

Executes the job command. Intended for batch/idle windows. Read-only benches.

Usage:
  python3 scripts/benchnest-run-one.py --job '{"id":"j1","action":"run-now","command":["python3","scripts/bench-kanban-triage.py","--lanes","l0","--limit","1","--out","/tmp"]}'
"""
from __future__ import annotations
import argparse, json, subprocess, time

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('--job', required=True, help='JSON job object with action and command[]')
    ap.add_argument('--allow-idle', action='store_true')
    ap.add_argument('--dry-run', action='store_true')
    args=ap.parse_args()
    job=json.loads(args.job)
    action=job.get('action')
    if action not in ('run-now',) and not (args.allow_idle and action=='queue-idle'):
        print(json.dumps({"ok":True,"skipped":True,"job":job.get('id'),"action":action})); return
    cmd=job.get('command') or []
    if not cmd:
        print(json.dumps({"ok":False,"error":"missing command","job":job.get('id')})); raise SystemExit(2)
    if args.dry_run:
        print(json.dumps({"ok":True,"dry_run":True,"job":job.get('id'),"command":cmd})); return
    t0=time.monotonic()
    p=subprocess.run(cmd, text=True, capture_output=True)
    out={"ok":p.returncode==0,"job":job.get('id'),"rc":p.returncode,"elapsed_s":round(time.monotonic()-t0,2),
         "stdout_tail":(p.stdout or '')[-2000:],"stderr_tail":(p.stderr or '')[-1000:]}
    print(json.dumps(out, ensure_ascii=False))

if __name__=='__main__':
    main()
