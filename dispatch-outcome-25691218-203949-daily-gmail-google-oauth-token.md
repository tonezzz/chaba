# Dispatch outcome — gmail-auth-health-timer (SEC-2587)

## Summary

The card asked for a daily tony-dell timer running `gmail-auth.py --check`
(and `google-calendar-auth.py --check`) so OAuth expiry is caught in <24h.

- **Gmail leg: already done upstream.** `gmail-token-watch` (card
  gmail-oauth-token-expires-every-7-days-t-a91796, merged 345af4ae +
  b86bf5f9) probes the refresh grant + Gmail profile daily on both
  ada-gmail-token slots (idc03 06:50, tony_dell 06:55) with consent-age
  fuse, blind window and deduped board-api /inbox alerts — strictly
  better than `--check`. No work needed.
- **Calendar leg: real residual gap, now delivered.** Nothing watched
  `ada-google-calendar-token.json`, which died twice on its own 7-day
  cycle before the 2026-12-18 consent-screen publish. This dispatch
  generalized `scripts/ops/gmail-token-watch.py` with per-service
  presets (`GMAIL_WATCH_SERVICE=gmail|calendar`) and declared
  `google-calendar-token-watch` on all four verified token hosts.

## What changed (branch dispatch/25691218-203949-daily-gmail-google-oauth-token)

- `scripts/ops/gmail-token-watch.py` — service presets; every
  GMAIL_WATCH_* field env-overridable; gmail defaults byte-identical.
  Calendar preset: token `ada-google-calendar-token.json`, profile
  `calendarList?maxResults=1`, state/off-switch/label/tags derived
  from watch name. Unknown service -> exit 2.
- `scripts/ada/google-calendar-auth.py` — `_write_token` records
  `consented_at` (parity with gmail-auth.py) for an exact fuse anchor.
- `docs/ssot/infrastructure/ssot.jobs.yml` — 4 new jobs:
  google-calendar-token-watch @ idc03 06:52, tony_dell 06:57, mn01
  07:00, tony_omen 07:03 (daily, persistent, 5m, emit_run,
  `env: GMAIL_WATCH_SERVICE=calendar` only).
- `scripts/render-jobs.py` — id added to FLEET_SHARED_IDS.
- `docs/ssot/infrastructure/ssot.secrets.yml` — ada-google-calendar-token
  slots corrected: added tony-dell + idc03 (verified live 2026-12-18).
- `systemd/generated/{idc03,tony_dell,mn01,tony_omen}/google-calendar-
  token-watch.{service,timer}` rendered; `docs/ssot/generated/jobs.*.yml`
  catalogs re-rendered after merging origin/master.
- `tests/ops/test_gmail_token_watch.py` — +3 ServicePresets tests.
- `docs/ssot/jobs/ops/2026-12-18-google-calendar-token-watch.yml` — trail.

## Verification

- `pytest tests/ops/test_gmail_token_watch.py` — 14 pass.
- `--selftest` — 6/6 legs green; calendar preset on missing file ->
  `token-missing [high]` naming google-calendar-auth.py, rc=1;
  unknown service rc=2.
- **Live probe on tony-dell** (this host): `GMAIL_WATCH_SERVICE=calendar
  --no-alert` -> `ok — token refreshes; 0 finding(s)`, rc=0; state
  seeded at ~/.local/state/google-calendar-token-watch.json
  (last_ok_at now, fp e017bfde, consent 2026-12-18T11:33Z).
- `render-jobs.py --check` — OK 527 jobs; `jobs-render-drift.py
  --repo-only` — 0 fail.
- Full `jobs-render-drift.py`: only expected FAILs — the 8 new units
  are "declared but never installed" on all 4 hosts (same class as
  master's own set-anomaly-scan) plus pre-existing unrelated
  dispatch-wt-clean description drift. idc01 unreachable (tolerated).

## Deployment status / done-when gap

Card has **no `verify.deploy_hosts` / auto_done_when**, so deploy-window
will not shortcut install. Path: merge -> chaba-repo-sync (hourly) ->
jobs-units-converge daily check copies committed manifests +
activates timers (jobs_units_apply=true). First elapse ~06:52–07:03
+≤5min jitter per host after install. jobs-render-drift host-check
will FAIL on the declared-but-absent units until then — expected,
converge closes it. I did NOT hand-install on tony-dell: the exec
checkout lacks the merged script, and the old script ignores
GMAIL_WATCH_SERVICE (would double-probe the gmail token).

## Notes

- Member calendar tokens (`ada-google-calendar-token-<member>.json`)
  are not watched — shared/tony slot only; extension = another job
  entry with GMAIL_TOKEN_FILE override.
- token-age warn (>5d) still assumes the 7-day fuse; the current grant
  is post-publish so a late-Dec medium finding would be informational.

lessons:
- Card specs age: gmail-auth-health-timer's gmail leg was superseded
  by gmail-token-watch hours before dispatch — always check sibling
  card comms + ssot.jobs.yml for an existing watcher before building.
- The real residual was the calendar leg: ada-google-calendar-token
  had NO watch despite dying twice pre-publish — "superseded" notes
  can cover only part of a card's spec; diff the spec line-by-line.
- Worktree bases lag origin/master: fresh renders produced stale
  gold-forecast-eval/set-stock-screen units — merge origin/master
  BEFORE regenerating committed manifests, and revert unrelated drift.
- jobs-render-drift full run is a cheap way to enumerate every
  declared-but-uninstalled unit fleet-wide (expected FAILs post-merge).
