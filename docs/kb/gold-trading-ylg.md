# Gold trading — YLG Gold Wallet (Tony)

Catalog entry for Tony's gold-trading account context. Discovered
2026-12-05 during the OPS-1797 bank-harvest alert analysis; memory-bank
twin at `ada-ha-bank-personal-tony` key `gold/ylg-wallet`.

## Account

- **Broker:** YLG Gold Wallet — YLG Corporation (บริษัทรรวนทอง YLG),
  653/19 Suanplu, Sathorn, Bangkok. App-based trading.
- **Member ID:** `00231489` ( appears in every confirmation email )
- **Products seen:** `YLGBGUSD` — **96.5% gold**, unit บาททอง (BG /
  baht weight = 15.244 g total → **14.710 g pure**). Registry also
  defines `YLGOZUSD` (oz) and `YLGKGUSD` (kg) — all currently 0 balance.
- **Payment rail:** **เป๋าตัง (Paotang)** e-wallet. Gold spends never
  appear as bank transfers — only the small KTB→PaotangPay top-ups
  (5k–10k THB bills payments) hit bank alerts. Reconcile gold activity
  from YLG emails, not bank feeds.

## Purity & pricing convention (corrected 2026-12-05)

YLG BG prices are **per baht-weight unit of 96.5% gold**, so spot
conversions MUST use the 96.5% factor — the earlier 100%-purity factor
(0.490) overstated spot-equivalent by ~3.5%:

- pure gold per BG = 15.244 × 0.965 = 14.710 g = 0.4729 troy oz
- **spot USD/BG = XAU_USD/oz × 0.4729**
- **spot THB/BG = XAU × USDTHB × 0.4729**
- Example 2026-12-04: $3,783.3/oz × 33.81 × 0.4729 = **฿60,504/BG**
  (= $1,790/BG)

Full methodology + corrected P&L: `gdrive:takeout-nest/classified/gold-ledger-notes.md`

## Live quote feed & measured spread (2026-12-09)

Public board, no login: `GET https://register.ylgbullion.co.th/api/price/gold`
(`Referer: https://www.ylg.co.th/`) — backs the quote tables on
ylgcorporation.co.th / ylg.co.th. Fields: `bar96.tin` = YLG buys =
**customer SELL** price, `bar96.tout` = YLG sells = **customer BUY**
price (THB per 1 บาททอง); `spot.tin/tout` = USD/troy-oz reference;
`exchange_sale`/`exchange_buy` = USDTHB. Same 96.5% bar family as the
Gold Wallet app, but the **in-app quote itself is unverified**.

Measured 2026-12-09 03:35–03:55 ICT (7 snapshots ~2.5 min apart;
GC=F ≈ 3,790, USDTHB ≈ 33.81):

- `bar96` spread **70–75 THB** on ~60,300 THB mid → **round-trip cost
  ≈ 0.12%** (0.116–0.124%). Stable across the window.
- Both quotes straddle YLG's own spot parity at ~±0.05–0.08% (using
  YLG's FX mid ≈ 33.85) — tight and near-symmetric.
- GC=F front month traded **+0.54–0.67% above** YLG's spot mid
  (futures basis). Both YLG quotes therefore print ~0.4–0.6% **below**
  GC=F parity — this is why real fills land "within ±0.5% of GC=F
  parity". The offset is common to both legs, so it cancels in
  round-trip P&L but inflates mark-to-market of open BG vs real
  YLG sell-out value by ~the basis.

Re-confirmed 2026-12-10 10:02 ICT (single snapshot): spread **70 THB**
on 60,610 mid → RT **0.116%**; bar96 mid within ~0.005% of spot×FX×0.4729
parity; GC=F basis +0.44% (3,798.9 vs spot mid 3,782.21).

`eval_steps.py` `COSTS_RT` default is now `[0.0015, 0.005, 0.010]`:
0.15% = measured ~0.12% + margin (app-vs-board and off-peak widening
unverified); 0.5%/1.0% retained as stress bounds per card
`ylg-gold-wallet-sell-spread-measure`.

Caveats: quoted spread only — no commission observed in confirmations,
but the Paotang THB↔USD settlement leg is unmeasured. Re-check on the
next real sell fill (record fill vs same-hour XAU close) to confirm
the app-side spread matches the public board.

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
  (34 rows; Dec-02 buy sourced from YLG email, `file=email:*`)
- Methodology notes: `gdrive:takeout-nest/classified/gold-ledger-notes.md`
- Photo register (partial): `gdrive:takeout-nest/classified/gold-slip-register.json`
- Harvested PDFs/statements: `gdrive:bank-statements/` (bank side)
- KTB statement decrypt password: `~/.config/secrets/ktb.txt`
  (vaulted as `ktb-pdf-password`, OPS-1797)

## Position snapshot (2026-12-05)

~**66 BG** (Nov monthly stmt: B/F 46 + Nov buys 10 = 56; + Dec-02 and
Dec-03 buys 5+5). Dec-2025 "pending" sell orders in the photo register
never executed — trust monthly statements over photo statuses.

Executed buys in window: **20 BG, $35,264.90** (Oct 2025 → Dec 2026).

| Date | Order ID | BG | USD/BG | USD total |
|---|---|---|---|---|
| 2026-11-16 | B-20261116-3532 | 5 | 1,837.74 | 9,188.70 |
| 2026-11-30 | B-20261130-14493 | 5 | 1,731.69 | 8,658.45 |
| 2026-12-02 | B-20261202-13166 | 5 | 1,717.18 | 8,585.90 |
| 2026-12-03 | B-20261203-21772 | 5 | 1,766.37 | 8,831.85 |

Last-3-buys P&L at 96.5% spot ($1,794.69/BG, corrected):
spot **+$844**; realistic −2% buy-back **+$306**.
(Pre-correction figures using $1,860/BG were ~2× overstated.)

## Maintenance

- `ylggoldwallet@` should be in the bank-alert-index sender list so
  confirmations/statements land in `gdrive:bank-alerts/` — currently
  NOT indexed (gap that hid the Dec-02 buy). TODO: add sender +
  Thai-format parser for `B-` order rows.
- Monthly statement PDFs are the P&L source — pull them when they
  arrive (first business days of the month).
