# dispatch-outcome — dispatch-runner liveness / stale run.1.log

Card: `dispatch-runner-liveness-stale-run-1-log-b5d53c` (OPS-1921)

## What was found

The card's premise located the bug in merge-sweep's `stale_running`
logic. Verification against the MEM-1884 timeline showed merge-sweep
was already correct:

- `stale_running` (scripts/board/merge-sweep.py `sweep_card`) fires only
  when `action.status=running` AND the task's `devin-task-<tid>` unit is
  absent from the live-unit set (`zombie_probe` → `systemctl --user
  list-units --state=active,activating`). Pure process liveness — on
  MEM-1884 it fired at 17:00, after the unit really exited (~16:59-17:00).
- The zombie lane's `idle_s` already uses the devin CLI per-pid logs
  (`devin_*_<pid>.log`) plus taskdir files — the right signal.
- `reap_stalled_claims` keys on live units + the runner's /ready
  heartbeat + a 6h claim-age floor. Safe.

The actual run.log-freshness consumer that can kill a runner was the
**Jev stagnation gate**: `scripts/jev/loop-gate.py`
`state_from_taskdir` computed `heartbeat_age_s` from taskdir artifact
mtimes only. `devin -p` prints narration only when the agent emits a
message, so `run.<n>.log` goes silent for long stretches during tool
calls — MEM-1884's run.1.log was quiet ~16:01-16:58 (+07) while the
session completed stage 5 and exited 0. A HALT verdict twice
(GATE_HALT_STRIKES=2, 900s cadence) would have SIGTERMed a healthy
runner mid-rollout.

Verified against the real artifacts on tony-dell:
`~/.local/share/devin/cli/logs/devin_20261206-145707_4030947.log` wrote
every minute 09:00-10:00 UTC (16:00-17:00 +07) — throughout the
run.1.log silence.

## What changed

- `scripts/jev/loop-gate.py` — `state_from_taskdir` heartbeat now folds
  in process-liveness beats: `_task_unit_pids(tid)` finds the active
  `devin-task-<tid>[.service|-fuN.service]` units' cgroup pids
  (same `cgroup.procs` technique as merge-sweep's REMOTE_ZOMBIE_PROBE)
  and `_proc_log_beats()` takes the freshest
  `~/.local/share/devin/cli/logs/devin_*_<pid>.log` mtimes. Signals now
  expose `artifact_age_s`, `proc_pids`, `proc_log_age_s` alongside the
  combined `heartbeat_age_s`; the judge prompt explains the semantics.
  Log glob widened `run.*.log` → `run*.log` (also catches the
  opencode lanes' `run.log`). Non-systemd hosts and dead units degrade
  to the previous artifact-only behavior.
- `scripts/board/runner-agent.py` — `_job_loop_state` docstring updated
  (no behavior change; it already delegates to `state_from_taskdir`).
- `tests/test_loop_gate.py` — 2 new cases covering the live-proc-beat
  path and the dead-unit fallback.
- `docs/ssot/jobs/board/2026-12-06-dispatch-runner-liveness-process-beats.yml`
  — full trail.

No heartbeat file was added to devin-dispatch.sh: a wrapper-touched
file would only prove the bash wrapper lives and would mask a hung devin
child from merge-sweep's zombie `idle_s` (which maxes over taskdir
files). The CLI's own per-pid logs are strictly stronger evidence and
need no new writer.

## Verification

- Live: inside this session's own `devin-task-*` unit on tony-dell,
  `_task_unit_pids` found 31 cgroup pids; `state_from_taskdir` reported
  `heartbeat_age_s=0.3`, `proc_pids=31`, `proc_log_age_s=0.3`.
- MEM-1884 counterfactual: old code would have shown heartbeat_age_s
  ~30-57min stale during the quiet window; new code reads <60s (proc
  log wrote every minute).
- `pytest tests/test_loop_gate.py` → 24 passed;
  `tests/board/test_runner_agent_gate.py` → 11 passed; py_compile clean.

## How to verify later

```
python3 scripts/jev/loop-gate.py --taskdir \
  ~/.local/share/devin-dispatch/tasks/<tid> --selftest   # shape only
python3 -m pytest tests/test_loop_gate.py -q
```

On a live dispatch host, `state_from_taskdir(<taskdir>)` should show
`signals.proc_pids > 0` and a fresh `proc_log_age_s` even when
`run.*.log` hasn't grown.

lessons:
- run.<n>.log in a dispatch taskdir is agent narration, not a
  heartbeat — devin -p only writes on agent messages; long tool calls
  silence it for an hour+. Never use its mtime as liveness.
- The devin CLI writes per-pid logs continuously at
  ~/.local/share/devin/cli/logs/devin_*_<pid>.log — map pids via the
  unit's cgroup.procs (systemctl --user show -p ControlGroup) for a
  true process-alive signal; merge-sweep's zombie probe already does.
- merge-sweep stale_running/zombie/reaper lanes were already
  unit-state + CLI-log based — check the actual consumer (the Jev
  gate via loop-gate) before assuming the named file owns the bug.
