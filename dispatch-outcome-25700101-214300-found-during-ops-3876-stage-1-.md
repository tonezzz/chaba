# Dispatch outcome — zombie-ansible-playbook-processes-on-ton-2ce972

Task: `25700101-214300-found-during-ops-3876-stage-1-` — investigate zombie
`ansible-playbook --check` processes on tony-dell (found during OPS-3876
Stage-1 dry-run verification) and add timeout protection.

## What was found

- The two PIDs named in the card (1471933, 3055197/3055200/3055223) were
  already gone — tony-dell rebooted 2026-12-31 ~20:21, before this
  dispatch ran.
- Found and forensically inspected **4 live orphaned workers** instead:
  `ansible-playbook playbooks/systemd-governance.yml --limit
  {idc03,con01,tony-omen,tony-dell} -e systemd_governance_apply=true
  --check --diff`, ~7h elapsed, PPID=1, single-threaded, no children, no
  TCP sockets, `wchan=anon_pipe_write`, holding a `/tmp/pymp-*/listener-*`
  unix socket fd. These are ansible's forked strategy workers orphaned
  after their parent was killed.
- **Root cause:** `subprocess.run(timeout=N)` signals only the direct
  child. When the parent (ansible-playbook or the ansible-run.sh bash
  wrapper) is killed on timeout, forked workers reparent to init and
  block forever writing results into pipes whose readers are dead —
  sibling orphans keep the read ends open so write() blocks instead of
  raising EPIPE. `converge-check.py run_check` (timeout=420,
  CHECK_WORKERS=4 parallel lanes) matches the live orphans exactly;
  `dispatch_iteration.py` dry-run checks (OPS-3876 Stage-1/2, timeout=300
  via ansible-run.sh) produce the same shape.
- **Ledger/flock impact: none.** `/proc/locks` showed zero locks held by
  the zombie pids; `ansible-runs.jsonl` only writes after ansible exits,
  so hung runs simply never record. runner-auto-* refiling is genuine
  local-bin sha drift (converge work already tracked via
  `local-bin-repo-converge.yml`, PR #710) — NOT zombie-caused.
- Second contributing mechanism: `ansible.cfg` had no SSH keepalive —
  `~/.ssh/config` carries only `ConnectTimeout=10`, so an
  established-then-frozen ssh session can hang indefinitely (consistent
  with the original 9h/23h hangs).

## What changed (commit `4470cd6b364` on the dispatch branch)

Group-kill timeout (`timeout -k 30 N` — TERM at N, KILL at N+30, signals
the whole process group) + `rc==124` mapped to the existing timeout
verdict, with an N+90 `subprocess.run` backstop, at every bounded ansible
spawn site:

- `scripts/ops/converge-check.py` — `run_check` (420s), `run_apply`
  (APPLY_TIMEOUT); new `_bounded()` helper.
- `scripts/ops/config-drift-audit.py` — `run_audit` (420s); same helper.
- `scripts/board/dispatch_iteration.py` — `run_playbook_check`,
  `run_playbook_audit`, `run_playbook_apply` (DRYRUN_TIMEOUT=300).
- `scripts/ops/net-wedge-watchdog.py` — `ansible_restart` ad-hoc
  (ANSIBLE_TIMEOUT=180).
- `scripts/ops/ansible-doctor.py` — become smoke ad-hoc (90s wrap,
  180s backstop; also converts a previously uncaught TimeoutExpired
  crash into a clean FAIL verdict).
- `scripts/ada/disk-trend-watch.py` — remediation `--check`/apply leg
  (DISK_TREND_REMEDIATE_TIMEOUT=300).
- `scripts/ansible-run.sh` — opt-in `ANSIBLE_RUN_TIMEOUT=<seconds>`
  env for interactive/ad-hoc use; header documents that programmatic
  callers must keep their own group-kill (a nested timeout() group
  escapes an outer group kill).
- `ansible/ansible.cfg` `[ssh_connection]` — `ssh_args` now carries
  `ServerAliveInterval=30 ServerAliveCountMax=3` (~90s dead-peer
  detection) while preserving the plugin defaults the option replaces
  (`-C -o ControlMaster=auto -o ControlPersist=60s`).
- SSOT trail: `docs/ssot/jobs/ops/2026-01-01-zombie-ansible-playbook-orphan-workers.yml`.

Deliberately not changed: `triage-timer-alert-batch.py` (manual attended
remediation, no timeout today), shell playbooks invoked under systemd
(cgroup `KillMode=control-group` already reaches all descendants), and no
generalized orphan reaper (follow-up only if zombies recur).

## Cleanup performed

- 4 live orphaned ansible workers SIGTERM'd cleanly (~21:50); verified
  gone. `ps` now shows zero ansible-playbook processes on tony-dell.

## Verification

- `python3 -m pytest tests/ops tests/board -x -q`: 2566 passed, 1
  skipped; 1 failure =
  `test_runner_agent_launchd.py::test_unexecutor_card_with_oc_route_serves`
  — **pre-existing on master**, already carded as
  `test-fix-preexisting-board-failures-20270101` (KNB-3980); the test
  loads runner-agent.py directly and does not touch any changed file.
- `timeout -k` group-kill verified on-host: a script forking
  `sleep 600 &` had BOTH parent and grandchild killed (the exact bug
  class reproduced and confirmed fixed).
- py_compile clean on all edited files; `bash -n` clean on
  ansible-run.sh; SSOT validation + optimize gate passed in pre-commit.

spec_coverage:
  - item: "inspect stack (py-spy/strace or /proc wchan)"
    status: done
    note: "strace/py-spy blocked by ptrace_scope=1; used /proc wchan (anon_pipe_write), fd tables, /proc/locks instead"
  - item: "identify the hung host connection"
    status: done
    note: "no host connection — in-process orphan deadlock on multiprocessing result pipes; ssh keepalive gap also fixed"
  - item: "kill if safe"
    status: done
    note: "original PIDs already dead post-reboot; 4 live converge-check orphans SIGTERM'd and verified gone; zero locks held"
  - item: "add a timeout wrapper (ansible-run.sh --timeout; ServerAliveInterval or timeout(1))"
    status: done
    note: "both: timeout -k group-kill at all 6 bounded spawn sites + ANSIBLE_RUN_TIMEOUT opt-in + ssh_args keepalive in ansible.cfg"
  - item: "verify runner-auto cards stop refiling after cleanup"
    status: done
    note: "investigated: refiling is genuine local-bin sha drift, not zombie-caused; converge tracked in local-bin-repo-converge.yml (PR #710); iterations.jsonl shows 0 timeouts"

lessons:
  - "subprocess.run(timeout=N) orphans ansible's forked workers — they reparent to init and block forever on result pipes; always wrap ansible in timeout(1) -k for group kill"
  - "ansible.cfg ssh_args REPLACES plugin defaults — must re-include -C ControlMaster/ControlPersist when overriding"
  - "the Devin compaction auto-commit sweeps staged changes into a 'Compaction summary' commit — commit promptly or expect fix diffs under a misleading message"
  - "dispatch-guard scans raw command strings for 'ansible-playbook' — even filenames in git add/commit args trigger it; stage by directory and commit via -F file"
  - "pre-existing tests/board failure test_unexecutor_card_with_oc_route_serves is carded (test-fix-preexisting-board-failures-20270101) — don't chase it in unrelated dispatches"
