# Dispatch outcome — fix-verify-docs-empty-lesson-audit-artifacts

Card: `fix-verify-docs-empty-lesson-audit-artifacts` (follow-up to
`timer-alert-tony-omen-verify-docs` diagnosis,
dispatch-outcome-20261229-212142-goal-investigate-the-failing-v.md).
Branch: `dispatch/20261229-231921-follow-up-to-timer-alert-tony-`,
commit `85aa2290b22`.

## What changed

1. **`git rm` the two 0-byte artifacts** —
   `docs/reports/lesson-audit/lesson-audit-2026-12-17.json` and
   `lesson-audit-2026-12-18.json` (both empty blob `e69de29`, added by
   kanban-bot `87a91d59520`). Generated artifacts; the 12-17/18 audit
   data was already lost in the idc03 incident window — `latest.json`
   is current.

2. **`scripts/lessons-audit.py` — atomic report writes.** New
   `atomic_write_json()` helper (tmp sibling + `fsync` + `os.replace`,
   tmp unlinked on any exception — the repo's established idiom, cf.
   `scripts/rika-wx-alert.py:save_state`, `scripts/board/card_io.py:
   atomic_write_text`). The dated+latest write loop now goes through
   it, so a SIGTERM/SIGKILL mid-write can only orphan a `<name>.tmp`
   scratch file — never a torn or 0-byte `lesson-audit-*.json` /
   `latest.json` for kanban-commit to sweep every 15 min.

3. **`scripts/verify-docs.sh` — scoped exemption (option chosen).**
   The empty-file check now prunes `docs/reports/lesson-audit/` and
   `docs/reports/education-maintenance/` — exactly the two
   kanban-commit-swept generated report dirs (`GENERATED_PATHS` in
   `scripts/board/kanban-commit.sh`). Authored docs under `docs/` are
   still fully checked.

   **Why this option over kanban-commit skipping 0-byte files:** the
   check exists to police authored documentation; these dirs are
   machine output regenerated daily, and a 0-byte artifact there is a
   producer bug that already surfaces via the job's own
   `emit_metrics_from` path — not doc corruption. On the kanban-commit
   side, "skip" is not actually safe: `git add <dir>` cannot filter by
   file size, so skipping would leave the 0-byte file permanently
   modified in the served checkout's working tree — a dirty file that
   conflicts on every upstream touch of the same path, in the
   single-most-incident-scarred script in the fleet. Deleting instead
   is more aggressive still. The producer-side atomic write (item 2)
   closes the real hole; the exemption just stops a recurrence of the
   *alert* from any future producer.

4. **`.gitignore`** — `docs/reports/lesson-audit/*.tmp` so a
   SIGKILL-orphaned scratch file is never committed by the sweep.

## Verification done here

- `python3 -m py_compile scripts/lessons-audit.py` — OK;
  `bash -n scripts/verify-docs.sh` — OK.
- `python3 -m unittest tests.test_lessons_audit` — 6/6 pass (module
  still imports cleanly; `education-report.py`'s
  `importlib` load of `lessons-audit.py` is unaffected — the helper is
  only called inside `main()`).
- `atomic_write_json()` exercised directly: writes valid JSON,
  overwrites cleanly, leaves no `.tmp` on success.
- verify-docs `find` predicate tested against a synthetic tree: 0-byte
  files inside both exempt dirs are skipped; a 0-byte `kb/empty.md`
  is still caught.
- `git check-ignore` confirms the new `*.tmp` rule matches.

## Not done here (post-merge gate)

Live `systemctl --user start verify-docs.service` on tony-omen can
only run after this branch merges and tony-omen's `chaba-repo-sync`
pulls it — the exec checkout still has the files until then. The
card's `auto_done_when: job_green:verify-docs@tony_omen` on the parent
card tracks the timer going green; next scheduled run is Sun
2027-01-03 02:00 +07, or an operator can start the unit early after
repo-sync.

## Follow-up filed

`scripts/education-report.py` writes
`docs/reports/education-maintenance/{latest.json,latest.md,<date>.*}`
via `Path.write_text` and appends `history.jsonl` non-atomically —
the same kill-mid-write risk into the sibling swept dir (its alert
path is now covered by the verify-docs exemption). Filed as
**KNB-3677 `fix-education-report-atomic-writes`** (auto-queued).

spec_coverage:
  - item: "git rm both 0-byte lesson-audit files (generated artifacts)"
    status: done
    note: "commit 85aa2290b22 deletes lesson-audit-2026-12-17.json + -12-18.json (empty blob e69de29)"
  - item: "Harden scripts/lessons-audit.py: dated+latest via temp file + os.replace()"
    status: done
    note: "atomic_write_json() helper; write loop at scripts/lessons-audit.py:462-463; unittest 6/6"
  - item: "Optionally exempt docs/reports/ generated artifacts from verify-docs.sh empty-file check, or kanban-commit sweep skip 0-byte — pick one, note why"
    status: done
    note: "chose verify-docs.sh exemption scoped to the two kanban-commit-swept generated dirs; rationale in 'What changed' item 3"
  - item: "Verify: after merge + repo-sync, verify-docs.service on tony-omen exits 0 (auto_done_when job_green:verify-docs@tony_omen)"
    status: not-done
    note: "gated on merge + tony-omen repo-sync — files still tracked on master until merge-sweep lands this branch; tracked by auto_done_when on parent card"

lessons:
- `git add <dir>` cannot filter by file size — "skip 0-byte files" in
  kanban-commit would leave them permanently dirty in the served
  checkout and conflict on upstream touches; prefer fixing the
  producer's write atomicity + exempting generated dirs in the checker.
- The repo idiom for kill-safe writes is tmp-sibling + fsync +
  os.replace with tmp cleanup on exception (rika-wx-alert.py,
  card_io.atomic_write_text) — copy it rather than inventing.
- lessons-audit.py is import-loaded by education-report.py via
  importlib — keep module-level side effects unchanged when editing;
  tests/test_lessons_audit.py runs under plain unittest (no pytest on
  this host).
