# Dispatch outcome — bank-tx-unparsed-alert-sources (attempt 2: conflict resolution)

## Context

Attempt 1 (tony-dell, branch `dispatch/25691219-014224-...`) implemented the
full spec — see `dispatch-outcome-25691219-014224-three-alert-jsonl-sources-on-t.md`
(landed via this merge). Live-verified on tony-dell: ktc 6→183 rows,
paypal 0→193, kasikornasset 0→64; eToro confirmed all-marketing.

Merge-sweep could not auto-land it: `tests/ops/test_bank_tx_index.py`
conflicted with master's `f5d6f5713c0` (statement parsers for
bangkokbank/kkp/thanachart-sec), which appended its own fixtures+test
classes at the same file tail. Tony answered the merge-conflict request:
"resolve — let devin resolve the conflict and land it ★". This attempt
( con01 ) did exactly that.

## What changed

- Merged `origin/dispatch/25691219-014224-three-alert-jsonl-sources-on-t`
  into `dispatch/20261219-085422-three-alert-jsonl-sources-on-t`
  (merge commit `71c5a492104`).
- Conflict resolution in `tests/ops/test_bank_tx_index.py`: **union** —
  kept master's statement-parser block (BBL/KKP/TNS fixtures,
  `_pdf_db`/`_with_pdf_db` helpers, `TestBblStatements`,
  `TestKkpStatements`, `TestTnsSecStatements`) AND the branch's alert
  block (`TestKtcParser`, `TestPaypalParser`, `TestKassetParser`,
  `TestNewSourceDispatch`). No test logic altered; the KTC/PayPal/KAsset
  fixtures (lines ~146–310) had already auto-merged cleanly.
- `scripts/ops/bank-tx-index.py` auto-merged cleanly; verified the union
  is semantically correct: master's `parse_bbl/kkp/tns_sec_statements`
  are chained into `stmt_iter` in `main()`, the branch's
  `parse_ktc/paypal/kasset_alert` are wired in `parse_alerts()`, the
  `currency` column (CREATE + guarded ALTER + both INSERT lists +
  `_dedupe_txns` GROUP BYs incl. `ktc:`/`ppay:`/`kasset:` doc prefixes)
  is intact. Tony approved the schema-migration option
  (`txns-schema-has-no-currency-column-and-t-64b431` → "Add currency
  TEXT column (default THB) via guarded ALTER").

## Verification

- `python3 -m pytest tests/ops/test_bank_tx_index.py -x -q` → **38
  passed** (was 31 on the branch + master's new statement tests = 38
  union; no test dropped or duplicated).
- No conflict markers remain; `ast.parse` clean on bank-tx-index.py.
- Live row-yield verification is attempt 1's (numbers above); the merged
  alert-parser code is byte-identical to what ran on tony-dell — the
  only delta vs. that verified code is master's additive statement
  parsers, which the merged test suite covers.
- This branch is based on current `origin/master` (`afa5c6d`) with the
  dispatch branch merged in, so merge-sweep's merge fast-forwards —
  the previous conflict cannot recur.

## Notes

- `tests/ops/test_gs_tools.py` errors on con01 (`No module named
  'numpy'`) — pre-existing environment gap, unrelated to this change.
- No `pipeline: ci` field on the card — card-pipeline not run.
- Did not re-run the indexer against tony-dell's live `~/bank-alerts`
  from con01: attempt 1 already verified yields on the real data, and
  re-running would mutate the live `txns.db` from a non-writer host.
  The monthly `bank-statement-harvest.timer` rebuild picks the merged
  code up on the next run after landing.

lessons:
- Dispatch-branch merge conflicts on test files: resolve as union when both sides append independent test classes at the same tail — check fixtures merged cleanly first, then keep both blocks verbatim.
- Con01 dispatch worktrees lack numpy — `pytest tests/ops/` broadly fails on unrelated files; scope test runs to the touched file.
- A dispatch branch based on current master + prior dispatch branch merged = fast-forward for merge-sweep; conflict resolution belongs in the retry worktree, not on the old branch.
