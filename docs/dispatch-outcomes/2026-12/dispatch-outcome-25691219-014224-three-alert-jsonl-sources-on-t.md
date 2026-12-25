# Dispatch outcome — bank-tx-unparsed-alert-sources (OPS-2422)

## What changed

`scripts/ops/bank-tx-index.py` (+513 lines): three dedicated alert parsers,
wired into `parse_alerts()` dispatch, following the `parse_kbank_modern_alert`
pattern:

- **`parse_ktc_alert`** (ktc.jsonl, onlineservice@ktc.co.th): card spend
  (online+offline, THB/USD/ZAR) → debit on `card-<last4>` pseudo-account;
  bill payments → card-side credit only (KBank-side debit already indexed
  by KPLUS alerts — no double-count); cash advances → debit on card +
  credit leg on the destination bank acct (krungthai when identifiable).
  Login alerts, due-date reminders, marketing all skipped. Spend mails
  carry no txn datetime — email date is the posting date.
- **`parse_paypal_alert`** (paypal.jsonl): payment receipts only.
  Direction OUT (receipts, automatic payments) vs IN (invoice payments,
  refunds, payments received) from subject class with body fallback.
  Amount prefers "You paid <amt> <ccy>" (outflow incl. fee), then sent
  amount + same-ccy fee, then received/refund phrases. `bank=paypal`,
  `account=paypal-balance`, `doc=ppay:<Transaction ID>`.
- **`parse_kasset_alert`** (kasikornasset.jsonl): K-Cyber Invest /
  K-My Funds "Confirming investment unit transactions" mails. Line-based
  cell parser for the bilingual TH+EN tables — Thai section wins, EN is
  fallback (no double-count of the echo). Order-ack mails (ตอบรับคำสั่ง*)
  skipped as superseded by confirms. Buy/switch-in = debit, sell/
  switch-out = credit (brokerage convention, same as TNS 'set').
- **eToro**: verified all 612 msgs are newsletters/marketing — stays on
  the generic parser, yields nothing (dispatch test asserts this).

## Schema decision: currency column (board request pending)

PayPal/KTC rows are genuinely multi-currency (USD/THB/EUR/JPY/ZAR), so I
implemented the **schema migration** option — `txns.currency TEXT NOT
NULL DEFAULT 'THB'` with a guarded `ALTER TABLE` for existing DBs
(backfills THB on all pre-existing rows). Board request
`txns-schema-has-no-currency-column-and-t-64b431` is still unanswered;
if Tony prefers channel-tag instead, the column is additive and easy to
drop. `_dedupe_txns` GROUP BYs now include currency, and the bank-ref doc
prefix list gained `ktc:`/`ppay:`/`kasset:`.

## Consumers updated

- `scripts/ops/bank-tx.py`: currency added to list/income/expense output.
- `scripts/search/fanout.py`: bank-txns hits select currency; non-THB
  amounts get a ccy suffix in the snippet.
- `docs/ssot/infrastructure/ssot.data-catalog.yml` +
  `ssot.search-indexes.yml`: bank-txns entries updated (fields, dedupe
  keys, volume, parser list).
- All other consumers use explicit column lists — appended column is
  backward-compatible.

## Live verification (tony-dell, `~/bank-harvest/txns.db`)

Ran worktree `bank-tx-index.py --alerts-only` (the live DB the harvest
timer rebuilds monthly from the live checkout — takes effect on merge):

| source | before | after |
|---|---|---|
| ktc | 6 | 183 (+16 krungthai cash-advance legs) |
| paypal | 0 | 193 |
| kasikornasset | 0 | 64 |

Date ranges sane (ktc 2016–2026, paypal 2012–2022, kasset 2013–2025).
Currency distribution: THB 9175 / USD 191 / EUR 5 / ZAR 1, zero NULLs.
31 tests pass in `tests/ops/test_bank_tx_index.py` (13 new: parser
contracts + dispatch routing + Subtotal→"POS" ccy regression).

## Notes / flags

- **kasset overlap**: `experiments/kasset-fund-recon/harvest/kasset-harvest.py`
  already harvests the same confirm mails to `~/bank-harvest/kasset_trades.jsonl`
  (roles confirm/order). txns.db rows are cash-flow legs; kasset_trades is
  the unit-position ledger — complementary, but consumers summing both
  should be aware.
- PayPal "POS" currency bug found and fixed during verification
  (`Subtotal`→`Total` prefix match + `[A-Z]{3}` eating "Pos"tage) —
  regression test added.
- Commit `b1f6ec36c0d` on `dispatch/25691219-014224-three-alert-jsonl-sources-on-t`
  (not pushed, per rails).

lessons:
- PayPal invoice bodies repeat amounts in line-item tables — `Total` needs `\b` (Subtotal matches otherwise) and `[A-Z]{3}` ccy needs a trailing `\b` (eats "Pos"tage→POS).
- kasikornasset confirm mails are bilingual TH+EN echoes of the same rows — parse only the Thai section (before the `Subject:` echo) or you double every txn.
- KTC bill-pay alerts are card-side credits only; the bank-side debit is already indexed by KPLUS alerts — emitting both legs double-counts.
- txns.db schema changes need four touch points: CREATE TABLE, guarded ALTER for existing DBs, both INSERT column lists, and _dedupe_txns GROUP BYs.
