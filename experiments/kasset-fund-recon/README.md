# kasset-fund-recon

Reconciliation of Tony's KAsset (K-Cyber Invest / K PLUS / Wealth PLUS)
fund trading history — three sources merged into one ledger:

1. **Trade-confirm emails** — Hotmail (2013+) + Gmail `aorandtuk` (2011-12)
   via Graph/Gmail API. `role=confirm` rows carry units+NAV+amount
   (authoritative fills); `role=order` rows are order-level acks.
2. **KAsset statement PDFs** — "Statement of Outstanding Units" /
   "Consolidated Statement" (ID-encrypted, decrypted with national ID).
   Parsed snapshots in `inputs/kasset-stmts/trading_account_snaps.json`.
3. **KBank PDFs** — monthly consolidated statements + savings-account
   statements in `~/bank-harvest/pdf-index.db` (FTS). Era B only.

## Layout

- `kasset-recon.py` — recon engine. Writes `kasset_ledger.jsonl`,
  `kasset_recon_report.txt`, `kasset_summary.json` into
  `$BANK_HARVEST_DIR` (default `~/bank-harvest`). Inputs fall back to
  `inputs/` when the live files are absent, so era A runs standalone.
- `harvest/kasset-harvest.py` — Hotmail Graph harvest ->
  `kasset_trades.jsonl` (needs `~/bank-harvest/hotmail-graph.py` +
  `~/.config/secrets/hotmail-graph.env`).
- `harvest/kasset-gmail-harvest.py` — Gmail harvest ->
  `kasset_trades_gmail.jsonl` (needs `~/bank-harvest/gmail-index.py` +
  `gmail-bank.jsonl` index).
- `harvest/kasset-nav-harvest.py` — daily NAV harvest ->
  `~/bank-harvest/kasset-nav/<FUND>.csv` for the 4 era-B funds
  (K-TREASURY, K-WPBALANCED, K-FIXED-A, K-FIXEDPRO). Scrapes the public
  kasikornasset.com fund profile pages (embedded daily NAV JSON — no
  auth, no K-My Funds API). Idempotent upsert by date; committed
  bootstrap snapshot in `inputs/kasset-nav/`.
- `live/my_funds.py` — renders `Education:My-Funds-Portfolio` via
  board-api `/lesson`; posts only when content changes.
- `inputs/` — committed snapshot of trades + statement parses (durable
  copy; live files on tony-dell `~/bank-harvest/` are authoritative).

## Eras

- **A — K-Cyber Invest 2011-2017**: statement-anchored avg-cost ledger.
  Confirmed units can only sell confirmed units; excess outflows and
  snapshot residuals become `auto_*` estimated flows (K-MONEY
  auto-subscriptions and un-emailed orders never generated confirms).
  Realized ≈ −฿390k, dominated by K-GOLD (−฿409k, gold bear market).
- **B — K PLUS / Wealth PLUS 2024-2026**: monthly statement snapshots +
  bank-verified cash legs + K PLUS switch acks + **order acks**
  (date+fund+amount, no units/NAV) used to attribute debits and verify
  residuals. Redemptions ฿4.97M, subscriptions ฿5.60M, realized ~+฿24k.
  All monthly residuals verified against order evidence (see
  `resid_explanations` in `kasset_summary.json`).

## Residual verification (era B)

`explain_residuals()` in `kasset-recon.py` classifies each monthly unit
residual: opposite-sign adjacent-month pairs are settlement straddles
checked against `_straddle_legs()` — buy legs via the month-end order
rule, sell legs matched to the actual bank redemption credit (the T+n
model misses holidays). Verdicts: `verified` / `partial` /
`no-order-evidence`. As of 2026-12: 3 pairs, all verified —
K-TREASURY Dec-24↔Jan-25 (฿300k month-end buy), K-WPBALANCED
Dec-25↔Jan-26 (฿214.7k redemption paid 5-Jan), K-FIXED-A
Sep-25↔Oct-25 (฿750k month-end redemptions). Zero unexplained.

## Known gaps (flagged in report)

- KFI3MAF/KFI6MAQ realized unknown (positions predate email coverage).
- K-OIL `end_units=13,150` — final exit Oct-2015→Dec-2015 uncaptured.
- K PLUS / Wealth PLUS order acks carry amount only — units/NAV still
  estimated, but at daily offer/bid when the kasset-nav series is
  present (trade-date for orders, settle-date for switch legs,
  credit-date−lag for STM redemptions) vs ~0.5% month-NAV otherwise.
  K-My Funds app has no API — not needed; the public fund pages carry
  the daily series.
- Monthly "Consolidated Statement" emails (Jul-2017→Apr-2018, 10 PDFs,
  national-ID encrypted) are harvested (pdf/txt pairs in tony-dell
  `~/bank-harvest/kasset-stmts/`) but cover the **ABPIF account
  000004025199969-000**, not the K-Cyber trading account — parsed into
  `abpif_account.snaps` in `trading_account_snaps.json`. Era A remains
  anchored at the last trading-account snap (2016-12); the 2017→2024
  trading-account gap stays uncovered (no KAsset statement emails for
  that account after May-2018).
- Statement PDFs and `pdf-index.db` are NOT in git (size/PII) — era B
  needs tony-dell's `~/bank-harvest/`.

## Ops

- `kasset-nav-harvest` (12h, tony-dell): daily NAV series ->
  `~/bank-harvest/kasset-nav/`.
- `kasset-trade-harvest` (weekly, tony-dell): both trade harvesters + recon.
- `kasset-my-page` (30m, tony-dell): recon + page upsert; the page shows
  a daily-mark table (latest published NAV) when the series is present.
- Declarations: `docs/ssot/infrastructure/ssot.jobs.yml`.
