# Dispatch outcome — gmail-statement-service (2026-12-09)

## What changed

Verify pass on card `gmail-statement-service` (OPS-1797, Gmail lane). Most of
the BUILD spec had already landed in earlier sessions — this change closed
the three real gaps and verified the DONE WHEN conditions live.

Commit `670165991d3` on `dispatch/20261209-033534-context-tony-wants-all-bank-st`
(17 files, +1215/-2). NOT pushed, NOT deployed — rendered units install via
jobs-units-converge on merge.

### Already in place (verified, not rebuilt)

- `scripts/ops/gmail-index.py` — the promoted stdlib scanner (identical to
  `/tmp/gmail-index.py` on tony-dell; estimate/scan/attachment, token refresh,
  doseq fix).
- `scripts/gmail.py`, `scripts/ops/gmail-mail-{archive,watch}.py` — live jobs.
- `ssot.secrets.yml` `ada-gmail-token` slot (kind: oauth-refresh, sensitivity:
  high) + per-host file entries tony-dell/idc03 + ansible `secrets_slots`
  entries — spec item 3 was already satisfied; I only refreshed consumer notes.
- `gdrive:bank-statements/index/gmail-bank.jsonl` — 3144-row baseline from the
  2026-12-05 scan (kasikornbank, kasikornasset, thanachartsec, citi, ktc, ktb,
  scb, bangkokbank domains).
- Hotmail lane (`scripts/ops/bank-harvest.py` + monthly
  `bank-statement-harvest` timer) is the PRIMARY bank-mail source — bank
  statements still arrive there (Kasikorn live to 2026-11).

### Added

- `scripts/ops/gmail-statement-index.py` — daily incremental index job:
  builds `newer_than:2d (from:<21 watchlist domains OR ...)` from
  `docs/ssot/apps/ssot.apps.bank-mail.yml`, scans via gmail-index.py,
  dedupes by message id, sorts newest-first, `rclone copyto` back to
  `gdrive:bank-statements/index/gmail-bank.jsonl`. Seeds local state from the
  gdrive baseline on first run; refuses to upload a partial index if the seed
  pull fails (state.json `seeded` flag, retried merge next run).
- `scripts/ops/gmail-bank-fetch.py` — targeted fetch: `--bank/--from/--to/
  --kinds/--limit` or `~/.config/gmail-bank-fetch.request` JSON (consumed on
  success). Resolves senders+folder via the watchlist, scans the local/gdrive
  index, downloads PDF attachments (format=full → attachments.get),
  best-effort decrypt (pypdf+dob.txt via ~/bank-harvest/venv python, system
  python3 fallback uploads raw `enc=no-pypdf`), uploads
  `gdrive:bank-statements/<folder>/<yyyymm>-<name>.pdf` — same flat naming as
  bank-harvest.py — manifest → `gdrive:bank-statements/_manifest-gmail.jsonl`.
  Resumable via `~/.local/state/gmail-bank-fetch/state.json`.
- `docs/ssot/apps/ssot.apps.bank-mail.yml` — durable watchlist SSOT: gmail
  domain query clauses + per-bank `statement|alert|marketing|other` sender
  buckets + hotmail lane mirror of bank-harvest.py SENDERS/DOMAIN_FOLDER.
- `ssot.jobs.yml` + rendered units (tony_dell):
  - `gmail-statement-index` — daily 05:45, persistent, 30m timeout.
  - `gmail-bank-fetch` — every 30m request-file poll (no-op ~50ms when no
    request), 2h timeout.
- `docs/ssot/jobs/infrastructure/2026-12-09-gmail-statement-service.yml` —
  decision/trail record.
- ansible `host_vars` ada-gmail-token consumers updated (added missing
  gmail-mail-watch.service on both hosts + the two new units on tony-dell).

### Drive-by drift fixes (required by jobs-render-drift gate)

- `systemd/generated/idc03/mcp-fleet-report.service` — removed stale third
  ExecStart (`mcp-fleet-findings.py`) that ssot.jobs.yml no longer declares.
- `systemd/generated/tony_dell/memory-recall-judge.{service,timer}` — rendered
  missing units for a declared job (already tracked as units-missing failure
  on card job-auto-health-tony-dell).
- `docs/ssot/generated/jobs.{idc03,tony_dell}.yml` — catalog regen.

## Verified live (on tony-dell)

- Index job end-to-end: seeded 1.8 MB baseline → scanned newer_than:2d (0 new
  — no bank mail in window) → merged 3144 rows → uploaded. ~9 s.
- `--lookback-days 45` run: found 1 row, deduped (+0), re-uploaded — dedupe
  path proven.
- Kasikorn fetch `--bank kasikorn --from 2008-01 --to 2012-12 --kinds
  statement`: 129 candidate msgs → **123 PDFs on
  gdrive:bank-statements/kasikorn/**, 0 errors, 677 s. Manifest (123 rows) →
  `gdrive:bank-statements/_manifest-gmail.jsonl`. Sample verified
  `encrypted: False, pages: 2`.
- 17 of 129 statement msgs are text/plain-only (no attachment — notification
  style); correctly skipped, verified via payload walk.
- Request-file mode: JSON with `kinds` as list parsed, dry_run consumed →
  renamed `.done-<epoch>`.
- `jobs-render-drift.py --repo-only`: clean. `test_render_jobs.py`: 35/35.
  SSOT validation in pre-commit: passed.

## How to verify / operate

- Index file: `rclone lsf gdrive:bank-statements/index/` and
  `rclone cat .../gmail-bank.jsonl | wc -l` (grows daily after units install).
- After merge + `jobs-units-converge` on tony_dell, timers appear as
  `chaba-gmail-statement-index.timer` / `chaba-gmail-bank-fetch.timer`.
- On-demand fetch: drop
  `~/.config/gmail-bank-fetch.request` =
  `{"bank":"kasikorn","from":"2009-01","to":"2012-12","kinds":["statement"]}`
  on tony-dell; the 30-min poll picks it up (or
  `systemctl --user start chaba-gmail-bank-fetch.service`).
- Off switches: `touch ~/.config/gmail-statement-index.off`;
  fetch has no off file — remove/disable the timer entry.
- State: `~/.local/state/gmail-statement-index/`,
  `~/.local/state/gmail-bank-fetch/` on tony-dell.

## Not done / follow-ups

- Units are committed but NOT installed — they go live on merge via the
  normal converge pipeline (dispatch rule: no deploy).
- krungthai.com (estimate ≥201) has mail but zero baseline rows; scb/bangkokbank
  are thin — sender-histogram scans needed to fill watchlist buckets.
- Full-history harvest for all banks = separate one-off batch per card NOTE
  (nest-worker pack pattern).
- 6 Kasikorn statement msgs in range had non-PDF or no attachments; 17 were
  text-only — no action needed.

lessons:
- Card spec said "scripts/gmail/gmail-fetch.py" but repo convention is
  scripts/ops/<name>.py — followed convention, noted in trail doc.
- gmail-index.py docstring advertises a --rcat flag that was never
  implemented — harmless but misleading; fetch/index scripts do their own
  rclone copyto instead.
- ssot.jobs.yml has no schedule-less dispatch type — "on-demand" jobs are
  modeled as cheap request-file pollers (every: 30m, exit-0 no-op).
- bank-harvest.py's venv (~/bank-harvest/venv, pypdf+cryptography) is the
  decrypt path; system python3 lacks pypdf — fetch exec prefers the venv.
- tony-dell rclone gdrive: remote also works from tony-macbook, but rclone
  config is $HOME-relative — overriding HOME for tests breaks it.
