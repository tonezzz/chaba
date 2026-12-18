# Dispatch outcome — gmail-oauth-token-expires-every-7-days-t-a91796

## What changed

Workstream 1 (monitor) is implemented, tested, and committed on
`dispatch/20261218-161907-two-workstreams-1-monitor-code` (commit
`eccdc0340cd`, 6 files, +642):

- `scripts/ops/gmail-token-watch.py` — new stdlib-only watchdog,
  modeled on `netdata-nodes-watch.py`. Daily checks: token file
  present/parses, `refresh_token` grant + Gmail `users/me/profile`
  GET (the `gmail.py whoami` equivalent), and token-file mtime age
  > `GMAIL_TOKEN_MAX_AGE_DAYS` (default 5d) as early warning before
  the 7-day Testing-mode cliff. Findings file deduped board-api
  `/inbox` entries (<=1/day per condition, 20h dedupe, priority
  high); exit 0 on completed checks per the OPS-0581 contract — a
  crashed run still fails the unit into job-health-sweep.
  Conditions: `token-missing`, `token-dead` (invalid_grant /
  invalid_client / unauthorized_client, or 401/403 from the API),
  `probe-error` (transport/5xx — never misreported as dead),
  `token-aging`.
- `docs/ssot/infrastructure/ssot.jobs.yml` — new `gmail-token-watch`
  job, host `tony_dell`, `on_calendar *-*-* 06:10:00`, persistent,
  timeout 2m, `emit_run: true`. Host choice: tony_dell is the
  always-on LAN host independent of idc03 (backup-heartbeat-watchdog
  rationale) and covers the dell-side consumers
  (gmail-statement-index, gmail-bank-fetch); idc03's copy is already
  exercised every 15min by gmail-mail-watch.
- `systemd/generated/tony_dell/gmail-token-watch.{service,timer}` —
  rendered via `render-jobs.py --host tony_dell --ids
  gmail-token-watch` (RandomizedDelaySec 5min, Persistent,
  ExecStopPost job-emit).
- `tests/ops/test_gmail_token_watch.py` — 8 unit tests (probe
  classification incl. 500-vs-dead, findings pipeline, durable
  suppression, green path). All pass; neighboring suites
  (render_jobs, jobs_render_drift, alert_exit, job_emit — 70 tests)
  still pass.
- `docs/ssot/jobs/monitoring/2026-12-18-gmail-oauth-token-watch.yml` —
  runbook/decision trail.

Workstream 2 (durable fix): board request
`durable-fix-for-the-7-day-gmail-oauth-ex-183c45` raised on the card
with three options; recommended = publish the OAuth consent screen
in GCP project 517766007004 (one-time console action by Tony).
Automated re-consent recorded as impractical (interactive Google
sign-in). No answer had arrived at session end — the request is the
decision record; once Tony picks, the runbook doc + job note already
cover both paths (`~/.config/gmail-token-durable` marker silences
the age check post-publish).

## Verification

- Dead path: the real `~/.config/secrets/ada-gmail-token.json` on
  tony-omen is the pre-12-13-fix copy (mtime 2026-12-08, 10.3d old) —
  probe returned `invalid_grant` -> `alert filed: token-dead` +
  `alert filed: token-aging` against a stub board-api; second run
  `alert muted (deduped)`; recovery `recovered (silent)`. Fake-token
  copy -> `invalid_client` -> token-dead; missing file ->
  token-missing.
- Green path: local stub endpoints (`GMAIL_TOKEN_URI` /
  `GMAIL_PROFILE_URI` overrides) -> `ok — gmail token refreshes +
  profile ok`. Live-token green on tony_dell is pending first timer
  fire post-install; `render-jobs.py --check` = OK 515 jobs.

## How to verify / finish

1. Merge this branch (card files union-merge; ssot.jobs.yml is a
   normal file — watch for conflicts).
2. Install: `render-jobs.py --host tony_dell --ids gmail-token-watch
   --install` or let ansible `jobs-units-converge.yml` pick it up;
   confirm `systemctl --user list-timers chaba-gmail-token-watch.timer`
   active on tony-dell and first run rc=0 in job-runs.
3. Tony answers the board request; if "publish consent screen",
   after re-consent run `touch ~/.config/gmail-token-durable` on
   tony_dell to silence the age check.

lessons:
- A token file's own `token_uri` field overrides endpoint env
  defaults — test stubs need a token JSON without that key.
- `scp` does not preserve mtime, but gmail-auth.py's write-then-scp
  flow still lands remote mtime ~seconds after consent, so file age
  is a usable issuance proxy for the 7-day expiry window.
- Testing-mode OAuth expiry is from issuance, not sliding use — the
  12-13 token died on schedule while exercised daily; a daily probe
  alone can never prevent it, only warn.
- tests/ops convention: importlib-load the script module, monkeypatch
  module globals (e.g. GMAIL_PROFILE) and sys.argv, unittest + local
  HTTPServer stub — no network needed.
