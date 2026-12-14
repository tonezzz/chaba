# Dispatch outcome — timer-alert-tony-dell-aihub-credit-usage-sweep

## What was done
Read-only investigation of `aihub-credit-usage-sweep.service` on tony-dell
per card spec: pulled `journalctl --user -u aihub-credit-usage-sweep.service`
over ssh (BatchMode), read the sweep script + ssot.jobs.yml contract in this
worktree, and cross-referenced CMS `timer-timeline-tony-dell`
(ada-cms-pages, MDDB, updated 2026-12-13T10:10Z).

## Findings (diagnosis posted to card)
- The unit is **not crashing**. `scripts/ops/aihub-credit-usage-sweep.py`
  exits 0/1/2/3 = ok/warn/crit/error by design; the job declares
  `expected_alert_exit: true` in ssot.jobs.yml.
- The card's original 12-04 14:42 run is **rotated out of the user
  journal** (retention starts 2026-12-10). Card evidence captured 12-05
  shows `ExecMainStatus=2` → exit 2 = crit — a real finding (Devin
  `remaining_balance_usd` $3.55, on_demand $6.97; Gemini prepaid depletion
  tracked on gemini-prepaid-depleted-20261204).
- Retained journal shows the failure mode evolved:
  - 12-10 → 12-11 (6 runs): exit 3 — `"timed out waiting for extension to
    consume 4 command(s)"` after 420s; Chrome browser had been closed ~55h
    (script comment documents this streak; chrome self-heal via
    systemd-run was added).
  - 12-12 → 12-13 (5 runs): exit 1 — all four captures succeed; sole
    non-ok check `devin_usage: warn` (balance $3.55 < $5 warn threshold).
    Journal prints `alert filed: devin_usage:warn`.
- CMS `timer-timeline-tony-dell` corroborates exactly: last run 12-13
  14:46, result=exit-code, exit=1.
- **Card-churn root cause:** `timer-sentinel` (`_live_verify`/`fire`)
  treats any `systemctl Result=exit-code` as suspicious and never consults
  `expected_alert_exit`; `job-health-sweep` DOES honor it via
  `ALERT_EXIT_MARKERS`. Two watchdogs disagree → every warn/crit run
  reopens/comments this card (4 reopen cycles in 9 days).

## Deliverables
- Diagnosis posted as card comms on
  `timer-alert-tony-dell-aihub-credit-usage-sweep`.
- Trail doc: `docs/ssot/jobs/ops/2026-12-13-aihub-credit-usage-sweep-exit-code-diagnosis.yml`
- Follow-up card filed: `timer-sentinel-expected-alert-exit-gap` (OPS-2335)
  — teach sentinel the expected_alert_exit contract.
- This outcome file. No system state modified; no commits to default
  branch; nothing pushed/deployed.

## How to verify
- `ssh tony-dell 'journalctl --user -u aihub-credit-usage-sweep.service
  --since "2026-12-12" --no-pager'` — see status=1 runs with
  `alert filed: devin_usage:warn`.
- MDDB `ada-cms-pages` key `timer-timeline-tony-dell` — exit-code/1 row.
- `scripts/ops/aihub-credit-usage-sweep.py` exit-code docstring (lines
  16-20) and `eval_devin_usage` warn threshold (balance < $5, line ~541).
- `scripts/ada/timer-sentinel.py` `_live_verify` vs
  `scripts/ops/job-health-sweep.py` `alert_exit_ok`.

lessons:
- tony-dell user journal retention is ~3 days — timer-alert cards citing
  runs older than that cannot be journal-verified; rely on card evidence
  comms + CMS timer-timeline + job-runs.jsonl.
- aihub-credit-usage-sweep exits 1/2 on warn/crit findings BY DESIGN —
  nonzero exit is the alert contract, not a crash; check the report JSON's
  `status`/`checks[].status` before calling it failed.
- timer-sentinel and job-health-sweep disagree on expected_alert_exit —
  sentinel will keep reopening cards for contractual nonzero exits until
  OPS-2335 lands.
