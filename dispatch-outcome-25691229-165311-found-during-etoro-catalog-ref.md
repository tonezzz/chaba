# Dispatch outcome — ha-ssot-ui-ha-yml-regenerated-every-15m-54cb0b

## Summary

Implemented Tony-approved option (c): strip volatile fields from the
git-tracked `stacks/web/public/apps/ha/ssot.ui.ha.yml` artifact, then give
it a commit-cadence via an ExecStart twin on `network-scan-tony`.

Prior attempt (devin-task-20261229-152356) died in ~4s with exit-code —
an infra failure before any work; this run is the first real pass.

## Verify-by-surface (done first, per spec)

- Live `GET /apps/ha/ssot.ui.ha.yml` on both `tony-dell` and `idc02`
  edges returned `last_updated: '2026-12-07'` + `last_seen: null` — the
  stale committed snapshot. Served path confirmed:
  `web-srv-sync` (idc02, 15m) rsyncs `idc03:~/CascadeProjects/
  chaba-tony-dell/stacks/web/public/` → `~/web-srv/public/`, so only
  committed content is ever served.
- Exec checkout `~/CascadeProjects/chaba` file: `last_updated:
  '2026-12-29'` + fresh scan timestamps, ` M` modified — 22 days stale
  on the git side. Exposure was real.

## Consumer audit

`ha-common.js` is the only consumer of the UI file (grep over
`stacks/web/public` + `scripts/`); it renders label/ip/mac/
interface_id/type/source/status — never `last_seen`, `first_seen`, or
`config.last_updated`. Volatile timestamps remain in the gitignored
`data/ssot/infrastructure/ssot.ha-devices.yml` which
`build-dossier-devices.py` pushes to the HA dossier — untouched.

## Changes (commit 68791c1835f on dispatch branch)

- `scripts/build-ha-devices-ui.py` — `UI_DROP_KEYS = {ha_instance,
  last_seen, first_seen}` filtered from UI device rows;
  `config.last_updated` dropped from the UI doc. (Also fixed a stale
  docstring path `data/apps/ha/` → `stacks/web/public/apps/ha/`.)
- `scripts/lab-data-commit.sh` — optional `LAB_COMMIT_PREFIX` env
  overrides the `lab data` message prefix; default unchanged.
- `scripts/ha-ui-commit.sh` (new) — thin wrapper: label `ha-devices-ui`,
  pathspec `stacks/web/public/apps/ha/ssot.ui.ha.yml`, prefix `ha ui`.
- `docs/ssot/infrastructure/ssot.jobs.yml` — `network-scan-tony` exec
  string → list `[scan --push, ha-ui-commit.sh]`; ExecStart[1] runs
  only on ExecStart[0] success (oneshot semantics); note documents
  install path + first-evidence expectation.
- `systemd/generated/tony_dell/network-scan-tony.service` — re-rendered
  via `render-jobs.py --host tony_dell --ids network-scan-tony`;
  `jobs-render-drift.py --repo-only` clean (7 ok, 0 fail).
- `.gitignore` — removed the inert ignore line for the tracked file
  (vestigial from the untrack option; contradicted keep-tracked).
- `stacks/web/public/apps/ha/ssot.ui.ha.yml` — regenerated in-worktree
  with the live 2026-12-29 scan so the merge ships fresh topology
  immediately.
- `docs/ssot/jobs/infrastructure/2026-12-29-ha-ui-snapshot-commit-path.yml`
  — runbook (decision, surface verification, consumer audit, install
  path, steady-state expectations, follow-ups).

## Verification

- Generated UI file is yaml-equal to the live exec-checkout file minus
  stripped volatile fields (all 3 instances compared).
- Builder re-run → identical md5 (idempotent; unchanged topology = no
  diff = no commit).
- Scratch-repo test of `ha-ui-commit.sh`: no-op exits 0
  (`no data changes`); dirty run commits ONLY the pathspec file with
  message `ha ui: ha-devices-ui refresh 2026-12-29` (unrelated dirty
  file untouched). Push leg is the proven `git-safe-push.sh` (same as
  etoro/gold twins).
- `bash -n` clean on both scripts; ssot.jobs.yml `yaml.safe_load`
  clean; SSOT validation + ssot-optimize gate passed in pre-commit.

## Not done / handoff

- Install is post-merge standard flow (no deploy from dispatch):
  chaba-repo-sync lands script+manifest+unit on tony-dell exec, then
  jobs-units-converge installs `network-scan-tony.service`. First
  evidence = next 15m tick → `ha ui: ha-devices-ui refresh <date>` on
  origin/master or clean no-op. The exec checkout's dirty file
  converges on first post-merge scan.

spec_coverage:
  - item: "Verify-by-surface first: compare live /apps/ha/ device data vs exec checkout file"
    status: done
    note: "live edges serve 2026-12-07 snapshot (stale); exec file fresh — exposure confirmed real"
  - item: "DECISION NEEDED (a/b/c/d)"
    status: done
    note: "resolved by answered card request 2026-12-25 → option (c); implemented"
  - item: "(c) strip volatile fields (last_seen/discovered_at) from the committed artifact so it only diffs on real topology changes"
    status: done
    note: "UI_DROP_KEYS strips last_seen/first_seen/last_updated in build-ha-devices-ui.py; verified idempotent"
  - item: "then commit-cadence it"
    status: done
    note: "ha-ui-commit.sh ExecStart[1] on network-scan-tony via ssot.jobs.yml + re-rendered unit; install post-merge"

lessons:
  - "/apps/ha/ssot.ui.ha.yml is served from idc02 web-srv, which rsyncs the idc03 SERVED checkout — only committed content reaches users; exec-checkout regens are invisible until committed."
  - "ha-common.js never reads last_seen/first_seen/config.last_updated — safe to strip volatile fields from git-tracked UI snapshots when the only consumer is a static-file fetch."
  - "A tracked file listed in .gitignore is still tracked (ignore is inert) — the line was vestigial and worth removing once the keep-tracked decision landed."
  - "dispatch-guard blocks literal `git push` in exec commands even to local scratch remotes — test commit scripts via their no-op/commit paths and let the proven push leg ride."
