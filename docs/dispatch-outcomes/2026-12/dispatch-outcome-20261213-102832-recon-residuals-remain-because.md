# Dispatch outcome — kasset-kplus-transaction-source (OPS-2256)

Card: find a transaction-level source for K PLUS / K-My Funds fund
orders to close era-B recon residuals in `experiments/kasset-fund-recon`,
or document each residual as permanently un-closable.

## Result: done criteria MET — a transaction-level feed joined the recon

The order-ack feed (K PLUS + Wealth PLUS order emails, already
harvested as `role=order` rows in `kasset_trades*.jsonl`:
date+fund+amount, no units/NAV) was wired into `kasset-recon.py`.
Every era-B residual is now **verified** — zero unexplained.

### What changed (`experiments/kasset-fund-recon/kasset-recon.py`, +437/-22)

- `load_orders()` / `order_fund()` — all order acks; strips trailing
  parser junk from Fund Code (`K-WPBALANCED Amount (Baht): ...`).
- `era_b_recon(orders=)` — each bank debit matched to a buy ack
  (±5d, ±1%); the ack's fund beats the STM channel label (channel
  labels cross: WP orders for other funds debit as 'K PLUS', k-plus
  plan orders as 'Wealth Plus'). Fallback chain preserved:
  order-ack → channel → unit-growth → unmatched.
- `explain_residuals()` + `_straddle_legs()` — adjacent-month
  opposite-sign resid pairs checked against straddling orders.
  Sell legs match acks to the ACTUAL bank redemption credit (the
  modeled T+n lag misses holidays); buy legs use a month-end-order
  rule. Verdicts `verified|partial|no-order-evidence` go to the
  report and `kasset_summary.json → era_b.resid_explanations`.
- Ledger rows for subscriptions now carry `fund` + `attr_via`.
- Report: subscriptions section tagged `->FUND`; new "residual
  explanations (order-ack verified)" section replaces the old
  heuristic straddle check.

### Verified residuals (3 pairs, all settlement straddles)

| pair | resid (units) | evidence |
|---|---|---|
| K-TREASURY 202412↔202501 | −22,033 / +22,018 | Dec-31-24 ฿300k K PLUS buy ack → units Jan stmt (est 22,015u vs mag 22,025u). **This was the card's known unexplained residual — now explained.** |
| K-WPBALANCED 202512↔202601 | −21,428 / +21,000 | Dec-23-25 ฿214,659.43 sell ack; bank credit landed Jan-5 (est 21,105u vs 21,214u) |
| K-FIXED-A 202509↔202510 | −53,104 / +54,830 | Sep-29/30 sells ฿200k+฿550k, cash Oct-1/2 (est 52,924u vs 53,967u) |

Also fixed by attribution: K-WPBALANCED Sep-2025 resid dropped
−5,845→+30; every one of the 20 era-B debits now resolves to a fund
(via order-ack) — including the ฿60k paid from savings acct 6572
(confirmed: STM shows +60k in from KTB X3536 then "ชำระเงิน
บัญชีจองซื้อกองทุน" out, same day).

### Investigated dead ends (documented, no feed exists)

1. **8 'นำส่งเอกสารกองทุนรวม' emails** (Gmail aorandtuk, 2012–2017):
   all K-Mutual Fund E News deliveries of annual/semi-annual fund
   report download links (mostly K-GOLD). No transactions, no
   attachments.
2. **K-My Funds app**: no public API; manual CSV/Excel/PDF export
   only — confirmed in `docs/runbooks/investment-data-sources-kasset-set.md`.
3. **K-Cyber Invest era**: `ka.cyberinvest@` unit-transaction confirms
   already harvested (102 era-A confirm rows). Found but NOT
   harvested: 10 monthly "Consolidated Statement" emails
   (Oct-2017→Apr-2018, national-ID-encrypted PDFs) — position
   snapshots, not transactions; would extend era-A anchors ~16mo.
   No KAsset statement emails exist after May-2018 → 2018–2024 gap
   has zero email coverage.

### Files

- Commit `14c3651ab36` on `dispatch/20261213-102832-recon-residuals-remain-because`
  (worktree only, not pushed): `kasset-recon.py`, `README.md`,
  `docs/ssot/jobs/experiments/2026-12-13-kasset-recon-order-ack-residuals.yml`.

### How to verify

```
# on tony-dell, against live data without touching it:
BANK_HARVEST_DIR=/tmp/kasset-test-bh python3 kasset-recon.py
# expect: "pairs: 3 verified, 0 partial, 0 no-order-evidence;
#          singles flagged: 0"  and eraB totals unchanged
# (eraA realized -390,084.61; eraB proceeds 4,971,771.48;
#  subscriptions 5,595,350.00)
```

The weekly `kasset-trade-harvest` job on tony-dell runs this script —
the next scheduled run picks up the new report sections automatically
once the branch merges.

lessons:
- Bank-channel labels lie about fund identity: match order acks by date+amount, not the STM 'K PLUS'/'Wealth Plus' descriptor — the two platforms cross-route debits.
- Modeled settlement lags fail around holidays: match sell acks to the actual bank credit date instead of computing T+n (23-Dec order paid 5-Jan).
- Month-end orders strike units in the NEXT statement month while cash debits in the order month — a buy-side straddle mirror of the sell-side T+n straddle.
- Gmail index bodies are fetchable per-message via gmail-index.py api() even when only metadata was indexed — worth one fetch before declaring an email thread a dead end.
