# bank-tx non-kasikorn statement parsers — triage + coverage (2026-12-19)

Card: bank-tx-nonkasikorn-statement-parsers (OPS-2413). Parser:
`scripts/ops/bank-tx-index.py`; data: tony-dell `~/bank-harvest/pdf-index.db`.

## thanachart-sec 232 ok-doc triage

| Doc type | Count | Verdict | Rows yielded |
|---|---|---|---|
| TNS_D008 trade confirmation (Cash Balance 01-203979-0) | 160 | statement-bearing | 1/doc: net cash settlement (Net Customer Paid/Received), settle date, docno `tnsdoc:CN-/DN-…` |
| TNS_D007 trade confirmation (Cash Collateral 01-203979-1) | 3 | statement-bearing | same |
| TNS_M007 Monthly Statement of Account | 45 | statement-bearing | 1 row per nonzero cash-movement category per account (Sell/Buy, Deposit/Withdrawal, Interest, fees) — monthly aggregates, channel=`monthly-statement` |
| TNS_D021 Cash Deposit/Withdrawal Slip | 7 | statement-bearing | 1/doc, channel=`slip` |
| TNS_M008 WHT certificate (ภ.ง.ด.) | 8 | skip — tax doc, no txns | 0 |
| TNS_D024 Securities Transfer Slip | 6 | skip — moves shares, no cash | 0 |
| TNS_D029 personal-data change notice | 1 | skip — admin letter | 0 |
| TSD_2-2026 letter (x2 dup) | 2 | skip — info letter | 0 |
| bank=`thanachartsec` research (factsheets/ratings/FAQ) | 9 | skip — research | 0 |

Content-gated in `parse_tns_sec_statements()` — filename codes are not
trusted; the EN doc-title markers decide.

## Other banks

- **bangkokbank**: 6 `CreditAdvice_*.pdf` (BIZ iBanking outbound
  transfers, one txn/doc) -> `parse_bbl_statements()`, doc=`bblref:<bank ref>`.
  5 `TC_*` terms docs yield nothing.
- **kkp**: 19 `DEP002_*` deposit-account statements ->
  `parse_kkp_statements()` (TRN-code rows, balance-delta direction).
  `DEP008` dormant-fee notice, `ICARDPR`, `openaccountform` yield nothing.

## Verified row counts (real pdf-index.db + live txns.db, scratch HOME)

statement rows: 4570 kasikorn (unchanged) + 6 bangkokbank + 12 kkp +
231 set = 4819; txns.db total 8922 -> 9171. Regression guard quiet
(statement count grew, no collapse). Unit tests: 23 pass in
`tests/ops/test_bank_tx_index.py`.

Note: 'set' alert rows use account masks `2039790/2039791` while
statement rows use `01-203979-0/-1`/`203979-0` — the cross-source dup
watch join requires equal accounts so statement<->alert economic dupes
are NOT flagged; consumers should filter bank='set' with LIKE '%203979%'.
