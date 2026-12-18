# Dispatch outcome — deploy-map-conformance-report (OPS-2485), attempt 2

## What changed (commit 798ff5886c6 on dispatch/20261218-145141-goal-one-daily-read-only-repor)

1. **`scripts/deploy/deploy-map-audit.py`** (new, read-only) — parses every
   deploy path's declared unit map and diffs it against `systemctl --user`
   reality on each deploy target:
   - `deploy-ada` — `scripts/deploy-ada.sh` `host_config()` case arms
   - `deploy-diff` — `scripts/ops/deploy-diff.sh` `DEPLOY_POINTS` rows
     (a second hard-coded map that drifts independently — bonus catch)
   - `deploy-mn-ha-dev` — `DEV_SERVICE` default + host via ssot.services.yml
   - `promote-lane` — scope vocabulary check + lanes→prod-instance→
     quadlet unit resolution via ssot.services.yml
   - `ssot-jobs` — ssot.jobs.yml rendered `<id>.service/.timer` names as
     coverage only (jobs-render-drift.py owns declared-vs-installed)
   Reports MAPPED-MISSING / LIVE-UNMAPPED / MAP-UNPARSEABLE; quiet on
   clean (rc=0). `--cards` upserts `deploymap-auto-<host>` via board-api
   (converge-check lifecycle: create/reopen/comment/close).
2. **Job `deploy-map-audit`** in ssot.jobs.yml — con01, daily 07:10
   Asia/Bangkok, rendered units committed under
   `systemd/generated/con01/`. Install still requires merge → repo-sync →
   `render-jobs.py --host con01 --install` on con01 (standard job-card
   gate; noted in the job note + trail doc).
3. **System-report section** — ssot.reports.yml node `deploy-map-audit`
   (L1-producer, fleet child) + "Deploy-map conformance" section in
   `scripts/report-system.py` fed by the node meta.
4. **Checkout-origin fold-in** — `repo-sync-recover.yml` gains class
   `noncanonical-origin`: `repo_sync_origin_allow` only proved "looks like
   github"; new `repo_sync_origin_canonical` (`tonezzz/chaba(\.git)?$`)
   proves it is OUR repo. Flows through the existing
   ansible-repo-sync-report board_notify — no second origin job.
5. Trail doc `docs/ssot/jobs/ops/2026-12-18-deploy-map-conformance-report.yml`;
   unit tests `tests/ops/test_deploy_map_audit.py` (8 pass).

## Verified live (this run, on con01)

- Fleet probe rc=0; real drift found and carded:
  - **tony-dell**: MAPPED-MISSING `chaba-board-api.service`,
    `chaba-guest.service`, `chaba-monitoring-dashboard.service`
    (LoadState=not-found — stale maps post-migration) + 5 LIVE-UNMAPPED
    chaba-* units → `deploymap-auto-tony-dell` open in review.
  - **idc03**: 4 LIVE-UNMAPPED ada-* units (ada-relay-fwd,
    ada-scenario-full/smoke, ada-stt) → `deploymap-auto-idc03` open.
  - mn01/idc02/tony-macbook clean.
- `report-system.py --print` renders the new section with the findings.
- `render-jobs.py --check` OK (514 jobs); `test_render_jobs.py` 44 pass.

## How to verify

- `python3 scripts/deploy/deploy-map-audit.py` (fleet, read-only)
- `reports/deploy-map-audit/*.yml` + `meta.deploy-map-audit.yml`
- Board: `/card/deploymap-auto-tony-dell`, `/card/deploymap-auto-idc03`
- Next `ansible-repo-sync-report` run flags non-tonezzz/chaba origins as
  `noncanonical-origin` attention hosts.

## Notes / follow-ups

- First run surfaced REAL drift — the deploy maps on tony-dell are stale
  (three claimed units no longer exist there) and idc03/tony-dell have
  live units no deploy covers. Remediation belongs to the auto-cards /
  host-hygiene decisions, per spec.
- promote-lane contributes unit claims only where ssot.services.yml
  declares a quadlet for the prod instance's host+container; today that
  resolves to zero units (tony-ha/ada-ha on tony-omen have no declared
  service_unit) — the scope-vocabulary parse check still guards the file.

lessons:
- board-api has no card-field upsert — per-host audit cards need the
  converge-check lifecycle (GET /card -> POST /card | /action move |
  /comment | /action close); card YAML writes only persist from the idc03
  served checkout.
- deploy-diff.sh DEPLOY_POINTS is a second hard-coded unit map that
  drifts independently of deploy-ada.sh — worth folding into the same
  audit (done).
- promote-lane.sh has no systemd unit map; its surface is
  lanes→prod-instance→container, resolvable to units only via
  ssot.services.yml quadlet declarations.
