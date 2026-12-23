# Dispatch outcome — board-api-outbox-sweep-json-error-spam

## What changed

`scripts/board/board-api.py` — the durable commit-outbox sweep
(`_outbox_sweep` / `_outbox_process_entry` / `_outbox_record` /
`_outbox_quarantine`):

- **Permanent parse errors quarantine on first sight.** A sweep entry
  whose file raises `json.JSONDecodeError` or `UnicodeDecodeError` can
  never become readable, so it now goes straight to
  `<outbox>/dead/` with one loud stderr line + one focus-inbox alert
  (`why="is permanently unparseable"`) instead of waiting for
  `OUTBOX_FAIL_LIMIT` consecutive failures — which never arrived on
  idc03 because frequent board-api restarts zeroed the in-memory
  `_outbox_fail_counts`.
- **Mid-write guard.** `_outbox_process_entry` gives a parse-failing
  file younger than `OUTBOX_SWEEP_S` one free pass (returns quietly)
  so a sweep can't quarantine a file a pre-atomic writer is still
  writing during a rolling deploy.
- **Atomic outbox writes.** `_outbox_record` now writes
  `<sha>.json.tmp` + `os.replace` instead of `write_text` directly, so
  sweeps never read a half-written entry (the likely origin of the
  0-byte/corrupt snapshots on idc03).
- **Identical-error log dedup.** `_outbox_logged_err` tracks the last
  logged error text per file; repeat sweeps with the same
  (file, error) pair log nothing until the error changes or the entry
  recovers. Transient failures still count to `OUTBOX_FAIL_LIMIT` and
  quarantine with the original phrasing.
- **Selftest updated** (`--selftest` block for commit-outbox
  quarantine): covers fresh-corrupt free pass → age → immediate
  quarantine + single alert, journal-quiet re-sweeps, and the
  transient-failure count path via a valid-JSON/bad-`at` entry
  (ValueError is not a permanent parse error, so it still exercises
  `OUTBOX_FAIL_LIMIT`).

## Result

`python3 scripts/board/board-api.py --selftest` → `selftest ok`.
Observed in the run: exactly one `sweep error` + one `quarantined`
line per corrupt file; the second identical transient error was
suppressed by the dedup.

The ~4 corrupt host-logs outbox files already sitting in idc03's
`~/.local/state/board-api-commit-outbox/` will quarantine on the first
sweep after the served checkout picks up this commit and
`chaba-board-api.service` restarts — no manual cleanup needed.

## Verification

- `python3 scripts/board/board-api.py --selftest` → `selftest ok`.
- `pytest tests/board` → 548 passed, 1 failed:
  `test_dispatch_repo_domains.py::test_alias_inherits_canonical_meta`
  (KeyError 'ada-pi'). **Pre-existing/environmental, unrelated to this
  diff** — `dispatch_repos.repos()` reads the live
  `~/.local/share/devin-dispatch/repos.conf`, which on tony-dell lacks
  the `ada-pi` alias line that canonical
  `scripts/devin/dispatch-repos.conf` still carries. Same drift was
  already noted for tony-macbook. Filed as card
  `dispatch-repos-conf-ada-pi-alias-drift-tony-dell` (OPS-3040).
- Done-when journald check (`journalctl -u chaba-board-api.service`
  showing ≤1 `outbox sweep error` per corrupt file post-restart) can
  only run after merge + service restart on idc03 — dispatch rails
  forbid deploy/restart, so that verification is pending close-out.

spec_coverage:
  - item: "JSONDecodeError (and other permanent parse errors) treated as immediately quarantinable — move to dead/ on first sight with a loud log once"
    status: done
    note: "_outbox_sweep quarantines JSONDecodeError/UnicodeDecodeError on first aged sight; selftest asserts dead/ move + single alert"
  - item: "rate-limit identical (file, error) log lines"
    status: done
    note: "_outbox_logged_err suppresses repeat identical errors until text changes or entry recovers"
  - item: "Done-when: corrupt outbox .json produces at most one sweep error line ever (then quarantined), verified by journald count on idc03 chaba-board-api.service"
    status: partial
    note: "code+selftest verified; live journald count pending merge to master + chaba-board-api.service restart on idc03 (deploy outside dispatch rails)"

lessons:
  - "board-api outbox entries were written non-atomically (write_text) — a sweep could read a partial JSON and count it as a sweep failure; tmp+os.replace fixed the source, not just the symptom."
  - "In-memory fail counters + frequent service restarts = quarantine paths that never trip; permanent-error classes must bypass the counter."
  - "Selftest can simulate file age with os.utime — needed because the mid-write freshness guard keys on st_mtime vs OUTBOX_SWEEP_S."
