# dispatch outcome — bank-tx-nonkasikorn-statement-parsers

Card: `bank-tx-nonkasikorn-statement-parsers` (OPS-2413)
Branch: `dispatch/20261219-013042-1-write-parse-bbl-statements-f`
Commit: `f5d6f5713c0` — scripts/ops/bank-tx-index.py, tests/ops/test_bank_tx_index.py,
reports/2026-12-19-bank-tx-nonkasikorn-statement-parsers.md

## What changed

`scripts/ops/bank-tx-index.py` gained three statement parsers (same
yield-dict contract as `parse_statements()`), all routed into the
`stmt_iter` chain in `main()`:

1. `parse_bbl_statements()` — bangkokbank `CreditAdvice_*.pdf` (BIZ
   iBanking). One outbound transfer per doc: debit on the masked sending
   account (`939-0-xxx899`), counterparty `kasikorn:3402766572`,
   `doc=bblref:<Bank Reference No>`. The 5 `TC_*` terms docs yield
   nothing (content-gated on the field block).
2. `parse_kkp_statements()` — kkp `DEP002_*` "STATEMENT OF DEPOSIT
   ACCOUNT" docs. TRN-code rows (XDN/XWN/COM/INT/PPI/…), direction via
   running-balance delta like the kasikorn parser, channel = trailing
   teller/channel code (KKAPI/DD4400/PROMPTPAY), `period` = as-of month.
   DEP008 dormant-fee notice, ICARDPR and the account form lack the
   statement marker -> skipped.
3. `parse_tns_sec_statements()` — thanachart-sec triage (232 ok docs +
   9 `thanachartsec` research docs), content-gated per doc:
   - `Monthly Statement of Account` (M007, 45) -> one row per nonzero
     cash-movement category per account (Sell/Buy, Deposit/Withdrawal,
     Interest, fees) — monthly aggregates, `channel=monthly-statement`,
     deduped on statement month.
   - `Cash Deposit / Cash Withdrawal Slip` (D021, 7) -> single cash txn,
     `channel=slip`.
   - `Confirmation Note / Receipt / Tax Invoice` (D007/D008, 163) ->
     one row per doc: net cash settlement (Net Customer Paid/Received),
     settlement date, `doc=tnsdoc:CN-/DN-…`, balance = Cash Balance C/F.
   - Skipped: M008 WHT certificates (8), D024 securities transfer slips
     (6, shares not cash), D029 data-change notice (1), TSD letters (2),
     all `thanachartsec` research/factsheet docs (9).

## Verification (real data, tony-dell pdf-index.db + live txns.db)

Ran the modified script on tony-dell's real DBs via ssh into a scratch
HOME (`/tmp/btx-verify`, copies only — live `~/bank-harvest/txns.db`
untouched):

- `txns.db: 4904 statement rows -> 4819 after dedupe; total 8922 -> 9171`
- New statement rows: +6 bangkokbank, +12 kkp, +231 set (163 conf +
  61 monthly + 7 slip). kasikorn statement count unchanged at 4570.
- Regression guard printed no warnings (statement source grew).
- Cross-source dup watch printed nothing — see caveat below.
- `pytest tests/ops/test_bank_tx_index.py`: 23 passed (6 new tests:
  BBL debit, KKP directions+DEP008 exclusion, TNS confirmation/slip/
  monthly/non-statement/dedupe). Other tests/ops collection errors
  (numpy, PIL missing) are pre-existing env gaps, unrelated.

## Caveats / notes for reviewer

- 'set' statement accounts use `01-203979-0/-1`/`203979-0` formats while
  'set' alert rows use `2039790/2039791` — the cross-source dup join
  requires equal accounts, so statement<->alert economic dupes are not
  auto-flagged. Same economics now exist at two granularities
  (per-trade confirmations + monthly aggregates + settlement alerts);
  `channel` distinguishes them.
- M007 monthly rows carry gross IN/OUT per category (debit=OUT,
  credit=IN), faithful to the statement columns.
- BBL CreditAdvice Thai text is font-mojibake in FTS; parser uses the
  clean English labels only.
- The card's earlier ON HOLD note (locked-PDF e-doc passwords) does not
  apply: all parsed docs were already `status='ok'` in pdf-index.db.
- Once merged, tony-dell's `bank-statement-harvest` job picks this up
  automatically on its next run (it execs the served checkout's copy).

lessons:
- tns/sec FTS text interleaves two-column layout: Thai label and its EN
  label sit on adjacent lines — parse EN labels that follow the data
  line, and account numbers may appear beside the doc title rather than
  under an 'Account No.' label (needed a bare `\d{2}-\d{6}-\d` fallback).
- `Path.home()` respects `$HOME` — running ops scripts with a scratch
  HOME + copied DBs verifies against live data without touching it.
- reports/*.md is gitignored but tracked files exist — `git add -f` is
  the established pattern for report trails.
