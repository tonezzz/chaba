# Dispatch outcome — timer-alert-idc03-chaba-host-ready-check

## What the "failure" was

`chaba-host-ready-check.service` on idc03 is a weekly (Sun 06:00 +07)
R7 capability probe (`scripts/host-ready-check.py`). It exits 1 whenever
ANY declared capability probe fails — that nonzero exit **is** the
finding signal, by design ("Nonzero exit on any fail" in
ssot.jobs.yml). It is not a crash.

## Root cause of the 11-15 06:02 run

- The tony-omen `venv` capability probe
  (`python3 -m venv /tmp/.r7-venv-check` over ssh) returned non-zero at
  that moment — transient. Evidence: the focus-inbox alert file
  `docs/ssot/focus-inbox/2026-11-15-060511-host-ready-check.yml` (since
  cleaned) recorded fail-set `tony-omen:venv=fail`.
- The oneshot unit then stayed in `failed` state for a week
  (verified in the timer-timeline ledger on tony-omen:
  `svc_active=failed` held 11-14T23:06Z → 11-21T23:05Z), and
  timer-sentinel treats `failed` state as suspicious → filed this card.
- Same pattern repeated every Sunday since: 11-22, 11-29, 12-06,
  12-13, plus manual re-runs 12-15 and 12-19 — all exit 1 because real
  capability drift exists (currently `idc02:ollama_bge_m3=fail`,
  ollama :11434 refused — a genuine fleet finding).

This is the OPS-0581/OPS-2335 class: a finding-reporter job missing the
`expected_alert_exit` contract, so watchdogs read contractual exits as
broken activations and re-file timer-alert cards.

## What changed (commit 3510fac5920 on dispatch branch)

- `docs/ssot/infrastructure/ssot.jobs.yml` — declared
  `expected_alert_exit: true` on `chaba-host-ready-check`.
- `scripts/host-ready-check.py` — `maybe_alert()` now returns
  filed|muted|clear|error; main() prints `alert filed:` /
  `alert muted:` markers (ALERT_EXIT_MARKERS) so job-health-sweep, the
  timer-timeline collector, and timer-sentinel verdict contractual
  nonzero exits as completed activations. If the board-api /inbox post
  itself fails, the run still exits 1 with NO marker → still flagged.
- `docs/ssot/jobs/monitoring/2026-12-19-host-ready-check-alert-exit.yml`
  — full trail doc (evidence, timeline, follow-ups).

## Verified

- `python3 scripts/host-ready-check.py --host idc03` → rc 0 (clear path).
- `--host idc02` with seeded state → rc 1 + `alert muted: ...` marker
  (verdicted ok); with unreachable BOARD_API → rc 1 +
  `inbox alert failed`, no marker (still flagged — correct).
- `systemctl --user reset-failed chaba-host-ready-check.service` on
  idc03 → ActiveState=inactive; stale week-old failed state cleared.
- SSOT pre-commit validation passed; YAML parses.

## Notes / follow-ups

- The manifest change propagates to idc03's exec checkout via
  chaba-repo-sync (~hourly); no unit reinstall needed (no unit change).
  Next Sunday run (12-20 06:02) will print markers if it finds drift.
- idc02 `ollama_bge_m3` is still genuinely failing — that is the probe
  doing its job; tracked via focus-inbox, separate from this card.
- Persistent unchanged fail-sets now alert once and stay verdicted-ok
  (intended dedup); flagged in the trail doc as a quiet-mode tradeoff.

lessons:
- timer-alert cards on finding-reporter jobs (exit-code IS the signal) need `expected_alert_exit: true` + ALERT_EXIT_MARKERS prints, else the unit sits `failed` for a whole cadence and the sentinel re-files weekly.
- idc03 user journal is vacuumed fast — for old timer runs use the timer-timeline ledger on tony-omen (`~/.local/share/chaba/timer-timeline/ledger.jsonl`), which keeps per-sweep state.
- Deleted focus-inbox files are recoverable via `git show <rev>~1:docs/ssot/focus-inbox/<file>` — they carry the exact fail-set text.
- CMS `timer-timeline-<host>` leaf pages only cover 24h; MDDB doc fetch is `POST /v1/get {collection:"ada-cms-pages",key:...}` on :11027.
