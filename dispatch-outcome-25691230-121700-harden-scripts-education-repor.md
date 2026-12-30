# Dispatch outcome — fix-education-report-atomic-writes

Card: `fix-education-report-atomic-writes` (KNB-3677, follow-up to
`fix-verify-docs-empty-lesson-audit-artifacts` /
dispatch-outcome-20261229-231921-follow-up-to-timer-alert-tony-.md).
Branch: `dispatch/25691230-121700-harden-scripts-education-repor`.

## What changed

1. **`scripts/education-report.py` — atomic report emission.** New
   module-level `atomic_write_text()` implementing the
   `scripts/board/card_io.py` contract exactly: serialize ->
   `<name>.<pid>.tmp` in the SAME dir -> flush + fsync -> `os.replace`
   -> fsync dir, tmp unlinked on any exception. Kept as a local helper
   rather than importing `card_io` because `education-report.py` is
   deliberately degraded-mode safe — `load_exceptions` tolerates a
   missing PyYAML (returns a hold, artifacts must still be written);
   a top-level `import card_io` would add a hard yaml dep at module
   load and could kill emission entirely on a yaml-less host. The spec
   sanctioned "reuse the pattern", and this is the same pattern.

2. **Serialize once.** `report_json` and `report_md` are now built a
   single time after `notify` is set; `latest.*` and the `--dated`
   pair share the identical bytes (previously `json.dumps` +
   `render_md` ran twice under `--dated`).

3. **All write paths converted** — `latest.json`, `latest.md`,
   `<date>-education-maintenance.{json,md}`, `history.jsonl`, and the
   `--dump-fixture` dump (same line range; byte-identical content, no
   trailing newline added). `history.jsonl` keeps its existing
   read + same-day-dedup + append logic and now lands via one atomic
   rewrite — the spec's first offered option.

4. **`.gitignore`** — `docs/reports/education-maintenance/*.tmp` with
   the same comment style as the lesson-audit block, so a
   SIGKILL-orphaned `<name>.<pid>.tmp` scratch file is never swept +
   committed by kanban-commit. Verified with `git check-ignore -v`.

5. **`tests/test_education_report.py`** — new `AtomicWrites` class
   (4 tests): failure at rename preserves target + leaves no tmp;
   failure at fsync same; a REAL `SIGKILL` delivered to a subprocess
   parked inside the rename window leaves the old target bytes intact
   and at most a `*.tmp` orphan — never a 0-byte artifact; a `--dated`
   end-to-end run produces byte-identical latest/dated pairs, one
   deduped history line, and zero `.tmp` survivors.

## Verification done here

- `python3 -m unittest tests.test_education_report` — 17/17 pass
  (was 13, +4 new); also `tests.test_lessons_audit` +
  `tests.test_lessons_due` — 34/34 combined, no regressions.
- `python3 -W error::ResourceWarning` clean on the suite.
- Live run: `education-report.py --fixture ... --out-dir /tmp/edu-out
  --dated` produced all 5 artifacts, latest == dated bytes, rc=1 on
  the expected missing-exceptions hold.
- Kill-mid-write proof: the SIGKILL test runs the real
  `atomic_write_text` in a subprocess killed inside the rename window
  — target keeps prior bytes, only a gitignored `*.tmp` orphan can
  remain. Run against a tempdir on purpose: pointing `--out-dir` at
  the real `docs/reports/education-maintenance/` would overwrite the
  tracked live artifacts (`latest.*`, `history.jsonl`) with fixture
  data — the code path is directory-agnostic so the tempdir proves
  the same guarantee.
- `git check-ignore -v docs/reports/education-maintenance/
  latest.json.12345.tmp` matches the new rule.

## Not done / notes

- The real `docs/reports/education-maintenance/` artifacts were NOT
  regenerated — this branch only changes the writer; the next
  scheduled `chaba-education-report` run on idc03 exercises it live.
- `--dump-fixture` conversion is slightly beyond the literal artifact
  list but inside the stated line range and zero-risk (same bytes,
  atomic delivery).

spec_coverage:
  - item: "serialize the report once, then write each artifact via tmp+fsync+os.replace — reuse the pattern from lessons-audit.py:atomic_write_json or card_io.py:atomic_write_text"
    status: done
    note: "report_json/report_md serialized once; all 6 write sites via local atomic_write_text (card_io contract); scripts/education-report.py:560-592,676-697"
  - item: "history.jsonl (append-only): read existing + append + atomic rewrite, or tmp append-copy then os.replace"
    status: done
    note: "existing read+same-day-dedup kept, result written via atomic_write_text — scripts/education-report.py:688-697"
  - item: ".gitignore docs/reports/education-maintenance/*.tmp if scratch files are named *.tmp"
    status: done
    note: "scratch files are <name>.<pid>.tmp; rule added .gitignore:191-194, git check-ignore verified"
  - item: "Verify: python -m unittest/pytest for touched tests"
    status: done
    note: "tests.test_education_report 17/17 (+4 new AtomicWrites tests); lessons_audit+lessons_due 34/34 combined OK"
  - item: "a simulated kill mid-write leaves no 0-byte file under docs/reports/education-maintenance/"
    status: done
    note: "test_sigkill_mid_write_leaves_no_zero_byte_artifact — real SIGKILL in rename window, tempdir (real dir untouched to protect tracked artifacts); mechanism is path-agnostic"

lessons:
- education-report.py must stay importable + runnable without PyYAML
  (load_exceptions degrades to a hold and holds STILL write artifacts)
  — don't import card_io at module top just to reuse atomic_write_text;
  a local copy of the pattern is the dependency-free option the spec
  allowed.
- Path.replace() is the atomic rename — patching pathlib.Path.replace
  (or os.replace) in a subprocess is a reliable way to park a writer
  inside the kill window for a real SIGKILL test.
- unittest.mock.patch("os.fsync") also intercepts the dir-fsync, but
  the file fsync raises first so tmp cleanup still runs — failure at
  either stage leaves target + no orphan.
