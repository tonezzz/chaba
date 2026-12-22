# Dispatch outcome — board-api-outbox-sweep-json-error-spam spec-gap remainder

## What this dispatch covered

Only the uncovered spec item: the live journald verification of the
done-when on idc03. The code fix itself (immediate quarantine of
JSONDecodeError/UnicodeDecodeError, identical-error log dedup, atomic
outbox writes) was already merged by the parent dispatch
(c2e9797fc14 → bd0c9480 on origin/master) — not redone here.

## Live verification on idc03 (the deliverable)

Preconditions confirmed first:

- `chaba-board-api.service` (systemd --user on idc03) runs
  `~/CascadeProjects/chaba-tony-dell/scripts/board/board-api.py` — the
  served checkout, which contains the fix (`_outbox_logged_err` present;
  bd0c9480 is an ancestor).
- Service `ActiveEnterTimestamp` = 2026-12-22 16:31:01 +07; the fixed
  `board-api.py` landed in the checkout at 16:30:56 — the running
  process loaded the fixed code.
- Outbox held zero `*.json` (the 4 original corrupt files were moved to
  `dead/` on 2026-12-19 by card board-api-outbox-corrupt-quarantine), so
  a passive journal count would have been vacuous — a live corrupt entry
  was required.

Test: injected a 0-byte
`~/.local/state/board-api-commit-outbox/devin-specgap-verify-20261222.json`
(mtime backdated 10 min to pass the mid-write fresh guard) at 17:17:19
+07. journald then shows, once, at 17:18:02:

```
board-api outbox sweep error on devin-specgap-verify-20261222.json: Expecting value: line 1 column 1 (char 0)
board-api outbox: board-api commit-outbox entry devin-specgap-verify-20261222.json is permanently unparseable — quarantined to dead/devin-specgap-verify-20261222.json, bytes preserved. First error: Expecting value: line 1 column 1 (char 0)
```

Recount after ~2 more 60s sweep cycles: `grep -c "outbox sweep error"`
since 17:15 = **1**, unchanged; no further outbox noise; the `*.json`
glob is empty and the entry sits in `dead/` (bytes preserved).

Side effect (by design): the quarantine posted one focus-inbox alert —
`docs/ssot/focus-inbox/2026-12-22-171802-board-api-outbox-quarantine.yml`
on the idc03 served checkout — proving the loud-alert leg end-to-end.
Safe to dismiss; it names the test file.

Trail doc: `docs/ssot/jobs/board/2026-12-22-outbox-corrupt-quarantine-live-verify.yml`.

## Commits

- This outcome doc + jobs trail on `dispatch/20261222-171538-remainder-of-board-api-outbox-`
  (docs-only; no code change — fix already on master).

## Verification

- `journalctl --user -u chaba-board-api.service --since "2026-12-22 17:15:00" | grep -c "outbox sweep error"` → 1
- `ls ~/.local/state/board-api-commit-outbox/*.json` on idc03 → no such file (glob empty)
- `ls ~/.local/state/board-api-commit-outbox/dead/` → includes `devin-specgap-verify-20261222.json`

spec_coverage:
  - item: "Done-when: corrupt outbox .json produces at most one sweep error line ever (then quarantined), verified by journald count on idc03 chaba-board-api.service"
    status: done
    note: "live-verified on idc03: injected 0-byte corrupt entry -> exactly 1 'outbox sweep error' journald line at 17:18:02 + single quarantine line; count stayed 1 after further sweeps; file in dead/. Trail: docs/ssot/jobs/board/2026-12-22-outbox-corrupt-quarantine-live-verify.yml"

lessons:
  - "journald 'since restart = 0 errors' is vacuous when the outbox glob is empty — the done-when needed a live corrupt injection (0-byte file, mtime backdated past OUTBOX_SWEEP_S) to exercise the path."
  - "Confirm the RUNNING process has the fix, not just the checkout: compare unit ActiveEnterTimestamp against the file's mtime — here restart was 5s after the pull, so the fix was live."
  - "Quarantine always posts one focus-inbox alert via do_inbox — live verification of the path necessarily leaves one clearly-labeled inbox entry; note it in the outcome so it isn't mistaken for a real incident."
