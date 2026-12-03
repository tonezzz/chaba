# Dispatch outcome — adhoc-timer-fleet-codify (OPS-1680 phase-A)

## What changed

Commit `99b94568e17` on `dispatch/20261203-142856-from-ops-1680-phase-a-sweep-20`:

- `docs/ssot/infrastructure/ssot.jobs.yml` — **56 new job entries** (153→209
  jobs). Every entry's schedule/exec/cwd/env/env_file was transcribed
  verbatim from the live hand-installed unit (dumped over BatchMode ssh
  from tony-dell, tony-omen, mn01, idc03, idc02, con01; macbook/kk-mac
  unreachable). Fleet-duplicated set codified: runner-tools-converge ×7
  hosts, devin-taskdir-prune +3 (omen/mn01/macbook), devin-watchdog ×3,
  chaba-render-memory ×3, chaba-repo-sync ×5, kk-mac-model-status ×2,
  ada-ocb-bridge-sync (idc02). Plus verified single-host user timers on
  idc03 (19), idc02 (9), tony-dell (11), tony-omen (8), mn01, con01,
  macbook.
- `docs/ssot/infrastructure/ssot.audit.hosts.yml` — all **76** "ad-hoc
  fleet timer" notes rewritten with owner tags (job-rendered /
  playbook-managed / host-local exception / RETIRE / already-declared).
  Zero `ad-hoc fleet timer` strings remain.
- `docs/ssot/jobs/infrastructure/2026-12-03-adhoc-timer-fleet-codify.yml`
  — trail doc: method, verdict categories, per-host job list, phase-3
  install/retire runbook.
- `systemd/generated/**` — rendered units for all new jobs (103 files).

## Verdict summary (all 76 census entries)

- **Job-rendered**: 60 (56 new + 4 already-declared needing `--install`
  normalize: devin-taskdir-prune idc03/tony_dell, gh-radar +
  xiaomi-cam-resolve tony-omen).
- **Playbook-managed**: 4 timer names — fleet-restic-backup (5 hosts;
  `fleet-restic.yml` role, staggered calendars in inventory) and
  runner-agent (dell/con01; `agent-runner.yml`/`deploy-runner-agent.yml`
  own the env contract — deliberately NOT a jobs.yml twin).
- **Host-local exceptions**: 8 system-scope units (render-jobs.py emits
  user units only) + 3 unverified macbook timers.
- **RETIRE**: tony-dell `ada-ocb-bridge-sync.timer` — dead since the
  `~/CascadeProjects/ada-bridge` checkout was removed; ExecCondition
  skips every run. Working bridge sync lives on idc02 (now job-rendered).

## Not done — phase 3 is gated

`render-jobs.py --install` only writes the **local** host's
`~/.config/systemd/user`; remote installs need the merged manifest in
each host's job-exec checkout, and this dispatch may not push. The
per-host runbook (exact `--ids` lists + verify steps + gated
unit-lifecycle.yml retire for the dell unit) is in the trail doc.

## How to verify

- `python3 scripts/render-jobs.py --check` → `OK 209 jobs, 8 hosts`
- `grep -c "ad-hoc fleet timer" docs/ssot/infrastructure/ssot.audit.hosts.yml` → 0
- `git show --stat 99b94568e17`
- After merge: run the install_runbook per host, then
  `systemctl --user list-timers` + journal check per unit.

lessons:
- render-jobs.py --install is LOCAL-ONLY (writes ~/.config/systemd/user of the host it runs on, no --host ssh) — remote installs require the merged manifest already in that host's exec checkout, so codify cards must sequence merge→repo-sync→install.
- ssot.audit.hosts.yml is comment-dense; surgical per-line note rewrites preserve comments where yaml round-trip would strip them.
- idc03 writer-host jobs intentionally exec from ~/CascadeProjects/chaba-tony-dell (served checkout) — preserve those absolute paths verbatim when codifying.
- tony-dell ada-ocb-bridge-sync was silently dead (ExecCondition on removed ada-bridge checkout) — census flags presence, not liveness; check ExecCondition targets when reconciling.
- runner-agent must stay ansible-owned (agent-runner.yml); a jobs.yml twin re-creates the duplicate-unit drift class.
