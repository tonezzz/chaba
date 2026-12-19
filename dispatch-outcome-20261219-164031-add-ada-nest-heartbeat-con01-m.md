# Dispatch outcome — fleet-heartbeat-coverage-gap

## What changed

- `docs/ssot/infrastructure/ssot.jobs.yml`: added three jobs cloning the
  existing ada-nest-heartbeat pattern (`dispatch: systemd`, `emit_run: true`,
  `every: 5m`, `timeout: 30s`, exec `scripts/ops/ada-nest-heartbeat.sh` → MDDB
  `ada-nest-heartbeats`):
  - `ada-nest-heartbeat-con01` (host `con01`, NEST_ROLE=exec-runner)
  - `ada-nest-heartbeat-mn01` (host `mn01`, NEST_ROLE=exec-runner)
  - `ada-nest-heartbeat-tony-macbook` (host `macbook` — the ssot host key;
    NEST_ROLE=devin-runner)
- Rendered + committed manifests under `systemd/generated/{con01,mn01,macbook}/`.
- Also rendered `systemd/generated/tony_dell/host-absence-watch.{service,timer}`
  — declared 2026-12-19 but never rendered; `test_render_jobs.py
  GeneratedTree` was failing on that pre-existing drift (44/44 pass now).
- Trail doc: `docs/ssot/jobs/monitoring/2026-12-19-ada-nest-heartbeat-coverage.yml`.
- Commit `e3890c16055` on `dispatch/20261219-164031-add-ada-nest-heartbeat-con01-m`
  (not pushed — dispatch close-out merges).

## Install evidence (job-card done-when)

Units were installed directly (scp rendered pair → `~/.config/systemd/user/`,
`daemon-reload`, `enable --now`) rather than via jobs-units-converge, because the
playbook consumes committed manifests and this branch is unmerged. ExecStart
points at each host's live `~/CascadeProjects/chaba` checkout which already
carries both scripts — repo-sync delivers nothing new.

- con01 (local): timer active, first service run rc=0, `beat ok con01`,
  job-emit `mddb 200`, next elapse +5min.
- mn01: `enable --now` ok, manual start rc=0, journal `beat ok mn01`,
  job-emit `mddb 200`.
- tony-macbook: same — rc=0, `mddb 200`. The card's launchd caveat did not
  apply: the ssh alias lands on Ubuntu 26.04 (`hostname -s` = `tony-macbook`)
  with a populated systemd user runtime.

## Verification

- MDDB `ada-nest-heartbeats`: fresh docs `heartbeat/{con01,mn01,tony-macbook}`
  (ts 09:42–09:43Z, roles exec-runner/exec-runner/devin-runner).
- `GET /host-status?host=con01` → `confidence: live`, `heartbeat_age: 74s`
  (was board_only / 12d stale). `?host=mn01` → live 52s; `?host=tony-macbook`
  → live 35s.
- `python3 scripts/render-jobs.py --check` OK (548 jobs, 8 hosts);
  `pytest tests/ops/test_render_jobs.py` 44 passed.

## How to verify later

```
curl -s 'https://idc03.taila0626a.ts.net:10000/host-status?host=con01' | jq .confidence
systemctl --user list-timers ada-nest-heartbeat-*.timer   # on each host
```

lessons:
- ssot host key `macbook` ≠ hostname: ssh `tony-macbook` is an Ubuntu 26.04
  box whose `hostname -s` is `tony-macbook` — heartbeat key matches
  host_status slug tokens, but job ids must use the card's `tony-macbook`
  name while `host:` stays `macbook`.
- jobs-units-converge only installs COMMITTED manifests — pre-merge unit
  installs still need the scp-units + `systemctl --user enable --now` path
  (or render-jobs --install shipped to the target); ExecStart resolves via
  the host's live checkout so no repo-sync wait is needed for script changes
  that are already deployed.
- `test_render_jobs.py::GeneratedTree` catches declared-but-never-rendered
  jobs — `host-absence-watch` (tony_dell, declared 2026-12-19) was failing
  the suite on a clean tree; render it when you touch the manifest anyway.
