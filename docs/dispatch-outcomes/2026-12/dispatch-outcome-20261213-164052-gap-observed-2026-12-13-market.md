# Dispatch outcome — job-install-verify-donewhen

Card: `job-install-verify-donewhen` — gap observed 2026-12-13:
market-news-refresh + wp-news-retention units were committed to
systemd/generated/idc03/ but never installed; both cards were
done/merged. Two-part fix: process (done-when templates) + audit
(drift surface).

## What changed (commit b78652d1280 on dispatch/20261213-164052-…)

### 1. PROCESS — done-when templates

The done-when contract for job cards now lives in four places:

- `docs/ssot/templates/card.yml` — new "job cards" block under the
  close-out contract: done-when MUST include
  `file_exists:systemd/generated/<host-key>/<job-id>.timer`,
  `service_active:<job-id>.timer@<ssh-alias>` (is-active=active; use the
  ssh alias e.g. tony-dell, not the ssot.jobs.yml host key), and first
  service run rc=0 or a documented reason it hasn't fired.
- `docs/ssot/kanban/ssot.kanban.yml` — `card_schema.spec` field documents
  the same MUST for any spec that adds/changes ssot.jobs.yml entries or
  systemd/ units.
- `scripts/board/dispatch_task.py` — TASK_RAILS (the dispatch prompt
  spec shared by kanban-dispatch and runner-agent via build_task_text)
  gained a job-cards rail telling every dispatched session that
  merge ≠ done for job cards and naming the auto_done_when pair.
- `docs/kb/devin-error-handling-standard.md` — §10 "Finished ≠
  verified" records the extra install leg for job cards.

Enforcement note: `service_active:` in auto_done_when is re-evaluated
by kanban-act every pass, so a job card carrying it holds in review
until jobs-units-converge / render-jobs --install actually lands —
that is the card-layer enforcement; jobs-render-drift is the audit
backstop.

### 2. AUDIT — jobs-render-drift.py

`scripts/ops/jobs-render-drift.py` (scheduled FAIL-level lane inside
`scripts/ops/ansible-audit-board.sh` phase-1, daily 06:30 on idc02):

- REMOTE_PROBE now also emits per-.timer `systemctl --user
  is-enabled` / `is-active` over the same ssh session; `_probe_host`
  returns (units, timers, err) and tolerates the legacy payload shape.
- Missing expected unit file: WARN → **FAIL** "declared but never
  installed". Previously deferred to audit-fleet-services
  expected_services, which only files a board delta and never fails
  the unit — exactly why the gap sat invisible.
- New `host-timer-state` check: an installed .timer that is not
  enabled/active FAILs (file present, schedule never armed).
  probe-error degrades to WARN; unreachable hosts stay WARN.

### Drive-by fix

`docs/ssot/generated/jobs.{idc03,tony_dell}.yml` regenerated via
`scripts/render-jobs-catalog.py` — committed catalogs were stale
(missing wp-news-retention, lab-news-headlines-archive,
vi-paper-monitor, vi-paper-refresh); the repo lane of jobs-render-drift
was already FAILing on master before this change.

## Verification

- `python3 scripts/ops/jobs-render-drift.py --repo-only` → 0 fail.
- Live probe `--hosts idc03` over real ssh: all 160 rendered timers on
  idc03 enabled+active — jobs-units-converge has since run (market-
  news-refresh next elapse 17:12 +07, wp-news-retention Sun 05:10 +07).
  The new state checks exercised end-to-end against live systemd.
- New `tests/ops/test_jobs_render_drift.py` (4 tests): clean install
  passes; deliberately-removed .timer → FAIL "never installed";
  installed-but-disabled/inactive timer → FAIL host-timer-state;
  unreachable host → WARN. Passes.
- tests/ops + tests/board dispatch-rails/build-task suites: 61 tests
  green.

## How to verify

```
python3 -m pytest tests/ops/test_jobs_render_drift.py -x -q
python3 scripts/ops/jobs-render-drift.py --repo-only
python3 scripts/ops/jobs-render-drift.py --hosts idc03   # live probe
```

Trail doc: `docs/ssot/jobs/infrastructure/2026-12-13-job-install-verify-donewhen.yml`.

lessons:
- jobs-render-drift's old WARN deferral assumed audit-fleet-services covered missing units — but that lane only files a board delta and never fails the unit, so 'declared but never installed' needs a FAIL-level gate.
- The remote probe now returns {"units","timers"}; keep the legacy plain-dict tolerance in _probe_host or a stale remote python silently disables state checks.
- auto_done_when service_active:<unit>@<host> needs the SSH alias (tony-dell), not the ssot.jobs.yml host key (tony_dell) — kanban-act ssh's the arg verbatim.
- docs/ssot/generated/jobs.*.yml catalogs drift independently of systemd/generated/ — regenerating units without re-running render-jobs-catalog leaves the repo lane red.
