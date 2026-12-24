# dispatch-outcome — dispatch-runner liveness / stale run.1.log (attempt 2)

Card: `dispatch-runner-liveness-stale-run-1-log-b5d53c` (OPS-1921)

## What attempt 1 left behind

Attempt 1 (tony-dell, branch
`dispatch/25691206-195326-context-2026-12-06-agent-decla`, commit
`da2feae4ffb`) did the actual fix correctly but could not land it:

- Verified merge-sweep's `stale_running`/zombie/reaper lanes already
  key on live `devin-task-*` units + `devin_*_<pid>.log` CLI logs —
  re-verified here at merge-sweep.py:1588 (`tid in active` from
  `zombie_probe` → `systemctl --user list-units --state=active,activating`)
  and REMOTE_ZOMBIE_PROBE:393-437. No run.log freshness anywhere.
- Found the real kill path: the Jev stagnation gate's
  `loop-gate.state_from_taskdir` computed `heartbeat_age_s` from
  taskdir artifact mtimes only — `run.<n>.log` is agent narration and
  goes silent for an hour during long tool calls (MEM-1884: quiet
  16:01-16:58 +07 while the runner finished stage 5). A HALT verdict
  x2 strikes would have SIGTERMed a healthy runner.
- Fix: heartbeat now folds in the freshest `devin_*_<pid>.log` beats
  of the task unit's cgroup pids; signals expose
  `artifact_age_s`/`proc_pids`/`proc_log_age_s`.

## Why attempt 1 failed to merge

`auto-merge not done: merge: runner-tooling pin contract gate blocked:
(failures=1)`. The commit edited `scripts/board/runner-agent.py`
(docstring-only) — a pinned source in
`scripts/devin/runner-tooling.manifest.json` — without bumping its
sha256. `pin_contract_gate` (dispatch_repos.py:2546) runs
`test_runner_tooling_contract.py` whenever a merge touches a pinned
source, and `test_pin_hashes_match_sources` failed. The follow-up
merge-sweep retry then died on a transient `git worktree add` 60s
timeout (host overload), so the branch sat pushed-but-unmerged.

## What this attempt did

- Cherry-picked `da2feae4ffb` onto current master — clean apply.
- Bumped the `runner_agent` sha256 pin
  (`81841177…` → `13cca2f6…`) and `updated` → 2026-12-06 in the same
  commit, per the manifest's own contract ("MUST update its sha256 in
  the SAME commit") and repo convention (every prior runner-agent.py
  change carries its pin bump).
- Recorded the pin bump in the jobs trail doc.

## Verification (re-run this session)

- `python3 -m unittest discover -s tests/board -p
  test_runner_tooling_contract.py` → 15 tests OK (the exact gate that
  blocked attempt 1).
- `python3 -m pytest tests/test_loop_gate.py -q` → 24 passed;
  `tests/board/test_runner_agent_gate.py` → 11 passed; py_compile clean.
- Live self-check inside this session's own `devin-task-*` unit on
  tony-dell: `_task_unit_pids` found 30 cgroup pids,
  `proc_log_age_s=0.1`, `artifact_age_s=17.3`, `heartbeat_age_s=0.1` —
  heartbeat follows the live process, not the quiet run.1.log.
- MEM-1884 timeline replay against the real artifact:
  `~/.local/share/devin/cli/logs/devin_20261206-145707_4030947.log`
  wrote in EVERY minute 09:00-09:59 UTC (16:00-16:59 +07) — 3055 lines,
  min 6/min even in the quietest minutes — spanning the entire
  run.1.log silence. Old code would have reported heartbeat_age_s
  ~30-57min stale; new code reads <60s throughout.

## How to verify later

```
python3 -m unittest discover -s tests/board -p test_runner_tooling_contract.py
python3 -m pytest tests/test_loop_gate.py -q
```

On any live dispatch host, `state_from_taskdir(<taskdir>)` should show
`signals.proc_pids > 0` and fresh `proc_log_age_s` even when
`run.*.log` hasn't grown.

lessons:
- runner-agent.py / devin-dispatch.sh / dispatch_repos.py and the
  other manifest sources are sha256-pinned — ANY edit (even a
  docstring) must bump scripts/devin/runner-tooling.manifest.json in
  the same commit or pin_contract_gate blocks the merge.
- A dispatched fix can be complete and pushed yet unmerged — check
  card comms for 'auto-merge not done' before assuming the work
  landed; the branch on origin is the salvage path (cherry-pick +
  fix the gate, don't redo the work).
- merge-sweep's 'worktree add timed out after 60 seconds' during
  host overload is transient infra noise, not a code failure — retry
  rather than debugging the diff.
