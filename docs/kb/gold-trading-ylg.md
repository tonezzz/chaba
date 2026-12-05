# Gold trading — YLG Gold Wallet (Tony)

Catalog entry for Tony's gold-trading account context. Discovered
2026-12-05 during the OPS-1797 bank-harvest alert analysis; memory-bank
twin at `ada-ha-bank-personal-tony` key `gold/ylg-wallet`.

## Account

- **Broker:** YLG Gold Wallet — YLG Corporation (บริษัทรรวนทอง YLG),
  653/19 Suanplu, Sathorn, Bangkok. App-based trading.
- **Member ID:** `00231489` ( appears in every confirmation email )
- **Products seen:** `YLGBGUSD` — 96.5% gold, unit บาททอง (BG / baht
  weight = 15.244 g). Registry also defines `YLGOZUSD` (oz) and
  `YLGKGUSD` (kg) — all currently 0 balance.
- **Payment rail:** **เป๋าตัง (Paotang)** e-wallet. Gold spends never
  appear as bank transfers — only the small KTB→PaotangPay top-ups
  (5k–10k THB bills payments) hit bank alerts. Reconcile gold activity
  from YLG emails, not bank feeds.

## Authoritative records (better than slip photos)

Sender `ylggoldwallet@ylgcorporation.co.th` (also
`ylggoldwallet@ylgbullion.co.th`):

- **Order confirmations** — subject `ยืนยันคำสั่งซื้อทองคำผ่านระบบเป๋าตัง`,
  body has วันที่ทำรายการ / รหัสสินค้า / **หมายเลขคำสั่งซื้อขาย
  `B-YYYYMMDD-NNNNN`** / จำนวนทอง / ราคาต่อหน่วย (Spot Price) /
  จำนวนเงิน USD.
- **Daily statements** — PDF attachment `daily_YYYYMMDD_00231489.pdf`
  with per-order rows + running BG balance.
- **Monthly statements** — PDF `monthly_YYYYMM_00231489.pdf` with
  B/F balance, period BUY/SELL totals + avg price, closing balance.
  **This is the source of truth for realized P&L and holdings.**

Slip photos (takeout-nest classify → `gold-slip-register.json`)
missed the 2026-12-02 trade entirely — email covers everything.

## Data locations

- Trade ledger (normalized): `gdrive:takeout-nest/classified/gold-ledger.csv`
- Photo register (partial): `gdrive:takeout-nest/classified/gold-slip-register.json`
- Harvested PDFs/statements: `gdrive:bank-statements/` (bank side)
- KTB statement decrypt password: `~/.config/secrets/ktb.txt`
  (vaulted as `ktb-pdf-password`, OPS-1797)

## Position snapshot (2026-12-05)

~**66 BG** (Nov monthly stmt: B/F 46 + Nov buys 10 = 56; + Dec-02 and
Dec-03 buys 5+5). Dec-2025 "pending" sell orders in the photo register
never executed — trust monthly statements over photo statuses.

| Date | Order ID | BG | USD/BG | USD total |
|---|---|---|---|---|
| 2026-11-16 | B-20261116-3532 | 5 | 1,837.74 | 9,188.70 |
| 2026-11-30 | B-20261130-14493 | 5 | 1,731.69 | 8,658.45 |
| 2026-12-02 | B-20261202-13166 | 5 | 1,717.18 | 8,585.90 |
| 2026-12-03 | B-20261203-21772 | 5 | 1,766.37 | 8,831.85 |

Spot reference used: XAU $3,795.15/oz ≈ $1,860.02/BG
(15.244 g/BG ÷ 31.1035 g/oz), USD/THB 33.99.

## Maintenance

- `ylggoldwallet@` should be in the bank-alert-index sender list so
  confirmations/statements land in `gdrive:bank-alerts/` — currently
  NOT indexed (gap that hid the Dec-02 buy). TODO: add sender +
  Thai-format parser for `B-` order rows.
- Monthly statement PDFs are the P&L source — pull them when they
  arrive (first business days of the month).
