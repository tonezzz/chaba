#!/usr/bin/env bash
# One-iteration BenchNest grind loop: probe -> plan -> (run selected) -> list sidecars.
# Read-only benches. Safe to run from cron/systemd timer/openchamber_schedule.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
JOBS="${1:-$ROOT/docs/bench/benchnest-jobs.example.json}"
OUT="${OUT:-/tmp/benchnest}"
mkdir -p "$OUT"
PROBE="$OUT/probe.json"
PLAN="$OUT/plan.json"

python3 "$ROOT/scripts/benchnest-probe.py" > "$PROBE"
python3 "$ROOT/scripts/benchnest-plan.py" --probe "$PROBE" --jobs "$JOBS" > "$PLAN"

echo "== probe =="
python3 -c "import json; d=json.load(open('$PROBE')); [print(r['type'],r['url'],'ok='+str(r.get('ok')), 'toks='+str(r.get('probe_toks_per_s'))) for r in d['resources']]"
echo "== plan =="
python3 -c "import json; d=json.load(open('$PLAN')); [print(p['action'],p['job'],p.get('reason','')) for p in d['plan']]"

# run only run-now jobs by default; pass --allow-idle to run queue-idle too
ALLOW_IDLE="${ALLOW_IDLE:-0}"
python3 - <<PY
import json, subprocess, sys, os
plan=json.load(open('$PLAN'))
allow=os.environ.get('ALLOW_IDLE','0')=='1'
for p in plan['plan']:
    act=p['action']
    if act!='run-now' and not (allow and act=='queue-idle'):
        continue
    # find command from jobs
    jobs=json.load(open('$JOBS'))
    job=next((j for j in jobs if j['id']==p['job']), None)
    if not job: 
        continue
    job= {**job, 'action': act}
    print('== run', job['id'], act)
    r=subprocess.run(['python3','$ROOT/scripts/benchnest-run-one.py','--job', json.dumps(job)], text=True)
    if r.returncode!=0:
        print('job failed', job['id'], r.returncode)
PY

echo "== sidecars =="
ls -1t "$OUT"/bench-kanban-triage-*.mddb.json 2>/dev/null | head -5 || true
