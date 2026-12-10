# Starboard / Natural Corp — money-flow record (2013–2025)

Card: `starboard-financial-record` (KNB-2042) · Compiled 2026-12-10 ·
Bank cross-check vs `txns.db` (OPS-2063, tony-dell `~/bank-harvest/`).

## Provenance and confidence

- **Source of record:** reconstructed from the `zz-Legacy-Archive` Hotmail
  mailbox (2012–2020 legacy tree, ~19.5k items) + invoice PDFs, sampled
  2026-12-07 (`docs/reports/mail-folder-catalog-2026-12-07.md`).
- **Sole surviving copy.** The original PST source is gone; this document
  + the mailbox folders are the only surviving record of these flows.
- Evidence lives in legacy archive folders: `2015 __Tony/2015 Gears/2015
  _Boards order` (36 msgs), Taco/SBW folders, gear thread Sep 2024–Apr 2025.
- Verification tags used below: **[mail]** = email/pay-slip/invoice evidence
  in the archive; **[bank]** = confirmed row in `txns.db` (bank alerts +
  statement PDFs); **[wiki]** = `Reports:Tony-Gear-Order-2024-25`
  (pageid 434, lastrevid 1191 at compile time).
- All invoice amounts THB unless noted. Billing entity: Starboard Co.,
  Ltd. via Antoine Lefebvre (2013–2018), then Pom/Taco (2018–2020).
  Natural Corp = natural-corp.com, Tony's own domain, billed inside Taco
  hosting at THB 7,200/yr.

## 1. Money received — freelance web/dev/hosting (NOT salary)

| Date | Invoice / item | Amount (THB) | Status | Evidence |
|---|---|---|---|---|
| 2013–2014 | SD quotations — domains, hosting, severne-archive | small, recurring (unquantified) | billed | [mail] |
| 2014-07 | INV.14.08 — SBW2015 product page | 25,000 | **PAID** (pay slip 25/07/2014) | [mail] |
| 2014-09 | SBW2015 website project — negotiated | 65,500 | accepted 06/10/2014 | [mail] |
| 2015-08 | INV.15.19 — SBW2016 website templates | 35,500 | billed | [mail] |
| 2015-08 | INV.15.20 — R&D board order | 325,475 contract (30% deposit 97,642.50 + balance 227,832.50) | **PAID** — see §2 | [mail] |
| 2016-02 | INV.16.02 — SBW2016 products/benchmarking | 33,000 | **PAID** | [mail] |
| 2016-03 | INV.16.04/05 — National Team page | 20,000 | billed | [mail] |
| 2016-07 | INV.16.07 — mail resend system | 8,500 | billed | [mail] |
| 2017-12 | INV.17.48 — SBW2017 website (largest single) | 68,000 | billed | [mail] |
| 2018-05 | INV.18.029 — SBW2017 completion | n/a in reconstruction | **PAID** (Joe/Tiesda approved 05/2018) | [mail] |
| 2018-08..12 | INV.18.055–077 — ~30 hosting/domain/staging invoices | unitemized | most paid per Pom ledger (refs KSB6657/BBL) | [mail] |
| 2019 | INV19108 AR staging / INV19110 domain / INV19111 Taco domains | 6,000 / 950 / 15,550 (= 22,500) | billed | [mail] |
| 2020 | INV20017 + INV20018 — Taco hosting 2019 + 2020 | 92,200 each (= 184,400) | billed | [mail] |

Quantified subtotal (excl. unitemized 2018 hosting run and SD quotes):
**THB 690,232.50** — consistent with the estimated total received of
~THB 640k–800k over 2013–2020 once the unitemized invoices are included.

**Verification caveat:** `txns.db` holds essentially no inbound-transfer
rows before 2021 (alert feed captured debits; statement corpus starts
2024). Zero Starboard-counterparty credits exist in `txns.db` — the
income side rests on mail/pay-slip evidence alone. That is precisely why
this record matters.

## 2. INV.15.20 payment chain — RESOLVED (no missing money)

R&D board order, contract value reconstructed as THB 325,475
(30% deposit 97,642.50 + balance 227,832.50).

1. **2015-08-13** antoine@star-board.com: "30% of the amount will be
   deposit to your account tomorrow morning" — deposit = 97,642.50.
2. **2015-08-14** deposit made (Nartnapha Ru… notification + payslip).
3. **2015-08-24** Tony: all 5 boards ready.
4. **2015-08-28** clubloongchat@csloxinfo.com "Fwd: invoice#2877" —
   supplier invoice, discount THB 20,000, transfer requested
   **THB 280,475** to _SHOP Patis Waiwong (P'Pop) — the board-cost payment.
5. **2015-08-28** niparat@star-board.com pay slip: Starboard paid
   Mr. Chirawat (invoice balance).
6. **2015-08-29** Tony → supplier transfer confirmed **[bank]**:
   txns.db kasikorn alert, debit 280,475.00, counterparty
   "_SHOP Patis Waiwong (P'Pop)" (ref TRTR150829562617934,
   acct 389-2-02349-1 per card comms).

The apparent "discrepancy" (supplier 280,475 vs invoice figure
227,832.50) is resolved: 227,832.50 was the *balance* Tony invoiced,
not the contract total; the supplier invoice covered the board cost on
a different basis. Contract 325,475 − supplier cost 280,475 =
~THB 45,000 margin before other costs. Related: 2015-12-18 Tony paid
IKP Manufacturing for gear order "IKPCN2015-832-2-tony".

## 3. Gear order "Tony's gear order" (2024-09-27, certified 100% personal)

Ordered via nat@star-board.com → nan@severnesails.com; shipped ex-China
(SV CH) + one air shipment. Full itemization + landed-cost reconciliation
in **[wiki]** `Reports:Tony-Gear-Order-2024-25`.

Items (19): Starboard iSonic 97+107 (quoted as 2025 iSonic Speed Slalom,
THB 23,500 each = 47,000); Severne Dyno 105 (EUR 989 quote); Severne
Blade sails 5.0/5.3/5.7/6.2/6.7 (USD 404/419/437/445/461 quote);
masts Gorilla G2 400 ×2, RDM Blue/Red 430/460; booms Severne Enigma
150/160/170; extensions Carbon Race 36/48cm.

### Bank-verified payments **[bank]** (txns.db, kasikorn)

| Date | Payee | Amount (THB) | Allocation |
|---|---|---|---|
| 2025-01-24 | ธันยาภัทร์ ติตะปัญ (X…; import tax/duty acct) | 8,277.00 | air-shipment duty |
| 2025-02-04 | OIA GLOBAL LO (SCB X5015) | 6,766.01 | air broker invoice BKK0015990 (brokerage 3,000 + amendment 1,000 + storage 1,949.54 + disbursement 400 + VAT) |
| 2025-02-05 | TIKI CORP LTD. (X3069) | 76,510.19 | gear settlement tranche |
| 2025-02-24 | TIKI CORP LTD. (X3069) | 47,000.00 | iSonic boards — pickup Taco office same day |
| 2025-04-29 | APX LOGISTICS SOLUTIONS | 26,750.00 | sea-freight LCL settlement (HKG→BKK, 6PKG/39.06KG/1CBM, USD 45/CBM + VAT ≈ USD 48; APX duty advance THB 8,312 settled same day) |
| 2025-06-23 | TIKI CORP LTD. (X4322) | 33,448.79 | gear settlement tranche |
| 2025-06-25 | TIKI CORP LTD. | 2,341.41 | gear settlement tranche |
| 2025-11-03 | TIKI CORP LTD. (X4322/X7053) | 123,060.34 | **unclassified** — same payee; possibly gear tail/second order |

Gear-window outflows (excl. the unclassified Nov payment):
159,300.39 (Tiki) + 26,750 (APX) + 6,766.01 (OIA) + 8,277 (duty)
= **THB 201,093.40**. Including the Nov payment: **THB 324,153.74** —
within ~THB 4,002 of the mail-based landed-cost figure THB 328,156
(revid 1191), suggesting the Nov tranche is likely part of the same
procurement but this is not proven.

### Resale / recovery

- **2025-05-13** credit THB 28,000.00 ← external KBank acct X4775
  (Somdej Mitprapari, boom buyer — confirmed by Tony) **[bank]**,
  source kasikorn/202506-STM_SA6572_01MAY25_31MAY25.pdf.
- Prior reconciliation: landed cost THB 328,156 vs resale recovery
  THB 28,000 → net gear position THB ~300k out-of-pocket **[wiki]**.
- Adjacent unclassified inflow: 2025-09-21 credit THB 27,766.45 ←
  TTB X1049 MR CHIRAWAT KOEICHAI **[bank]** — noted for completeness,
  not attributed to the gear order.

## 4. Related outbound flows (context, not income)

- **Taco Import Export Co., Ltd.** — Tony paid this entity 8 times
  2013-02→2015-12, total **~THB 252,398** (largest single 55,953.32 on
  2013-06-04; 32,263.71 on 2015-12-18). Same Starboard/Taco group that
  later billed Tony — flows ran both directions over the years.
- **2015-01-23** debit THB 2,000 → counterparty "ระบิน (Starboard)".
- **TIKI CORP LTD.** (บจก. ทิกกี้ คอรปอเรชั่น, X3069/X4322) — the 2025
  gear payee; likely the Taco-group entity that issued the KBank
  340-29-8306-9 account named in the gear thread (inference from
  payee/account/pickup coincidence, not proven).
- **Mr. Chirawat Koeichai** (จิรวัฒน์ เกยชัย) — recurring payee since
  2016 (the INV.15.20 supplier contact); ongoing business payments far
  exceed any single invoice and are out of scope here.

## 5. Open items

- Unitemized 2018 hosting/domain run (INV.18.055–077, ~30 invoices) —
  amounts live only in the mailbox/Pom ledger; not yet line-itemized.
- INV.18.029 amount not captured in the reconstruction.
- TIKI CORP 2025-11-03 payment (123,060.34) classification.
- 2025-09-21 credit from Chirawat (27,766.45) attribution.
- Whether any post-2020 Starboard income exists outside txns.db coverage
  (billing is recorded as ended 2020).
