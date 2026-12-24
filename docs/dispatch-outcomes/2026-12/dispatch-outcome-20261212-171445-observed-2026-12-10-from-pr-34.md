# Dispatch outcome — ssot-ci-ref-validation-13-errors

## What was done

Fixed all 13 `ssot-validate-refs.py` errors observed from PR #341 CI
(run 48491082400). Commit `700eaf3d530` on
`dispatch/20261212-171445-observed-2026-12-10-from-pr-34` (not pushed).

**Group 1 — data-catalog refs (10 errors).** The refs in
`docs/ssot/infrastructure/ssot.data-catalog.yml` had two defects:
(a) wrong path — they pointed at `docs/ssot/ssot.search-indexes.yml`,
which never existed; the registry actually lives at
`docs/ssot/infrastructure/ssot.search-indexes.yml` on master with all 11
index entries (mddb, board-api, embed-pool-shim, ssot-repo, hotmail-meta,
bank-manifest, bank-statement-pdfs, bank-pdf-index, bank-alerts,
gmail-index, info-find-cache);
(b) the `indexes[id=X]` list-item selector syntax was unsupported by
`get_path()`, which only understood dotted dict keys — so even with the
right path every anchor would have failed "missing key".

Fix: repointed all 10 refs to
`infrastructure/ssot.search-indexes.yml#indexes[id=X]` (the path the
card's recorded owner decision intended — the answer text's
"ssot.data-catalog.yml" target was a typo; self-refs would be
meaningless), dropped the stray `+ gdrive:search-index/findings/` prose
from the info-find-cache ref (that path already lives in the asset's
`location`/`census` fields), and extended `get_path()` in
`scripts/ssot-validate-refs.py` with `name[key=value]` list selectors
(additive; plain dotted paths unchanged).

**Group 2 — prose `ref:` values (3 errors).** Rewrote the three job
files' `ref:` fields to bare card IDs with lineage moved to `#`
comments, matching the existing convention (precedent:
`jobs/infrastructure/2026-12-05-litellm-liveliness-watchdog.yml`):
- `jobs/devnest/2026-12-09-nesttools-telemetry-agy-opencode.yml` → `OPS-2119`
- `jobs/devnest/2026-12-08-nesttools-telemetry-emit-schedule.yml` → `DEV-2061`
- `jobs/session-summary/2026-12-08-session-mining-gateway-tuning.yml` → `DEV-2022`

Also added `docs/ssot/jobs/infrastructure/2026-12-12-ssot-ci-ref-validation-fix.yml`
(job trail) and +2 unit tests in `tests/test_ssot_validate_refs.py`
covering the new selector (resolve + missing-id failure).

## Verification

- `python3 scripts/ssot-validate-refs.py` → `OK: 9889 SSOT file(s)
  parsed; no broken refs`, exit 0 (was 13 errors). **Done condition
  part 1 met.**
- `python3 -m unittest tests.test_ssot_validate_refs` → 4 tests OK.
- `node scripts/ssot-validate-all.mjs` → 9882 files, 0 errors, 87
  pre-existing warnings.
- `bash scripts/ssot-check-stale-urls.sh` → clean.
- Pre-commit hook ran SSOT validation + optimize check on changed files:
  passed.

## Important caveat — "CI validate is green" is NOT fully met on master

The validate job has **two more independent pre-existing reds**,
verified on the clean master tree (unrelated to this card, all files
predate this dispatch):

1. `python3 scripts/ssot-prose-smell.py` exits 1 — 6 flagged >40-line
   prose values in focus-inbox/jobs files (list in card KNB-2204).
2. `node scripts/ssot-optimize-gate.mjs` fails — 2 warnings absent from
   baseline, both on kanban card files that landed after the
   2026-10-11 baseline (hardcoded IPv4 in
   tony-omen-external-dns-outage card; missing `suggested` on an open
   request in iphone-slip-ingest-immich card).

Filed as **KNB-2204** (`ssot-ci-validate-still-red-after-ref-fix-b81c6a`,
backlog) so the remaining CI reds are not lost. Once this branch merges,
`ssot-validate-refs.py` will be green; full job green needs KNB-2204.

## Notes for reviewer

- The card's earlier board request was answered 2026-10-12 with a
  "repoint" decision, but the described fix never landed anywhere in git
  — this dispatch is the actual implementation. The answer's claim that
  "ssot.search-indexes.yml has no git history" is true only for the
  `docs/ssot/` root path; the `infrastructure/` file has full history.
  Repointing to it preserves the designed data-catalog →
  search-indexes linkage rather than the literal (nonsensical)
  self-reference the answer text implies.
- `ssot-optimize.mjs` regenerated `reports/SSOT_OPTIMIZATION_*.json`
  during verification; restored — not part of this change.

lessons:
- ssot-validate-refs.py `ref:`/`*_ref:` values containing '/' or '.'
  are parsed as file paths — prose sentences there always fail
  "missing file"; keep card lineage in `#` comments.
- Ref anchors support `file.yml#dotted.key` and now `list[key=value]`
  item selectors; bare card IDs (OPS-/DEV-/KNB-) are skipped as IDs.
- ssot-prose-smell.py and ssot-optimize-gate.mjs are separate CI gates
  in the same validate job — a green refs run does not mean green CI;
  check all steps before declaring "CI validate" done.
