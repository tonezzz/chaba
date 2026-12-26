# Dispatch outcome — board-api-outbox-corrupt-quarantine

Card: `board-api-outbox-corrupt-quarantine` (OPS-2738)
Branch: `dispatch/25691219-203033-in-scripts-board-board-api-py-`
Commit: `f8e3b4cd47e` — `fix(board-api): quarantine corrupt commit-outbox entries after N failures`

## What changed

`scripts/board/board-api.py` only (172+/68-):

- New tunable `BOARD_API_OUTBOX_FAIL_LIMIT` (default **5**) plus in-memory
  `_outbox_fail_counts` / `_outbox_first_err` dicts keyed by outbox
  filename. Restart resets counts — accepted per spec.
- `_outbox_sweep` per-file body extracted to `_outbox_process_entry(f)`;
  the sweep loop now counts consecutive exceptions per file. Any success
  (including the normal unlink/drop paths) resets the counter.
- New `_outbox_quarantine(f)`: at the limit it moves the entry to
  `<outbox>/dead/` (same filesystem `rename`, bytes preserved for
  forensics, timestamped name on collision), logs ONE loud stderr line,
  and posts ONE focus-inbox alert via `do_inbox` naming the file and the
  first error. The file leaves the `*.json` glob so the journal goes
  quiet; no per-sweep spam.
- Selftest (`--selftest`) covers: under-limit retry, quarantine at limit
  with byte preservation, exactly-one inbox alert containing filename +
  first error, quiet journal on later sweeps, and counter reset when a
  file recovers.

## Live files on idc03 — resolved

`~/.local/state/board-api-commit-outbox/` held exactly the 4 named files,
all **0 bytes** (`7703ece7…`, `a2c9acca…`, `bf52b0d5…`, `e147d6f8….json`,
mtime Dec 17 10:00) — empty stubs carrying no pending writes; nothing to
recover. Moved to `dead/` manually at 20:35 ICT (same layout the new code
uses). Verified: 0 `outbox sweep error` lines in the journal for the
sweeps after the move — the ~120/30min spam stopped immediately, before
the fix even deploys.

## Verification

- `python3 scripts/board/board-api.py --selftest` → `selftest ok`
  (quarantine path exercised end-to-end against tmp dirs).
- `git merge-base` check: no upstream commits touched board-api.py since
  branch point — merge will be clean for this file.
- Live journal check on idc03 post-move: quiet (0 errors / 2min window
  covering a full 60s sweep).

## Deploy note

The fix is not live until merged; kanban-commit's board-api self-restart
covers board-api.py diffs post-merge (per KNOWN_PITFALLS — verify
`ActiveEnterTimestamp` vs merge time if the pull races). Even without the
restart the live symptom is already gone (files quarantined by hand).

spec_coverage:
  - item: "track per-file consecutive failure counts; quarantine after N (suggest 5) consecutive failures to a dead/ subdir preserving bytes"
    status: done
    note: "BOARD_API_OUTBOX_FAIL_LIMIT=5, _outbox_fail_counts/_outbox_first_err, _outbox_quarantine -> <outbox>/dead/ via rename"
  - item: "log once loudly + post ONE board-api /comment or /inbox alert naming file + first error; no per-sweep spam"
    status: done
    note: "one stderr line + one do_inbox focus-inbox entry per quarantined file; selftest asserts single alert"
  - item: "inspect the 4 live files on idc03; recover content or confirm junk"
    status: done
    note: "all 4 were 0-byte stubs (no pending writes); moved to dead/ 20:35 ICT, journal verified quiet"
  - item: "selftest covers the quarantine path"
    status: done
    note: "--selftest block asserts under-limit retry, quarantine, single alert, counter reset; selftest ok"
  - item: "journal goes quiet"
    status: done
    note: "0 outbox sweep errors in post-move journal window on idc03"

lessons:
  - The 4 'corrupt' outbox entries were 0-byte files — likely a crashed/interrupted `_outbox_record` write_text; `write_text` is non-atomic, a future hardening could write tmp+rename like the restore path does.
  - `_outbox_sweep` reads `OUTBOX_DIR`/`OUTBOX_FAIL_LIMIT`/`INBOX_DIR` as module globals at call time — selftest monkeypatches via `globals()[...]` like the existing INBOX_DIR pattern.
  - `do_inbox` is safe to call from the sweep thread (no flock needed; `_queue_commit` filters non-REPO paths) — set `BOARD_API_COMMIT=0` in tests to keep the commit worker out of it.
