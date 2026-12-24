# Dispatch outcome — cash-sources-verify (cash_summary.json gaps[])

## What was done

Verified the live `~/bank-harvest/cash_summary.json` on tony-dell
(generated 2026-12-13T13:09+07) gap-by-gap against primary sources,
resolved the BANPUU question, and tightened the collector.

### BANPUU disposition — RESOLVED (was card item 4)

The 31,900 "BANPUU" shares in TTB Wealth 01-203979-0 were **not
lost, not cashed out, not moved to another broker**. They were
converted by the Bangchak amalgamation:

- Banpu PCL traded as BANPU → renamed **BANPUU** eff. 2026-07-17
  (to free the ticker); Banpu Power = BPP. Both merged into NewCo
  "Banpu PCL" trading as **BANPU**; registrar accepted 2026-07-31,
  delist effective in trading 2026-08-03, first trade 08-04.
- Final swap ratio (announced 2025-12-26 after the BPP general
  offer): **1 BANPUU → 0.38242 NewCo**.
- Statement proof (decrypted TNS_M007 series via the collector's
  own `_fetch`/`_pdf_text` on tony-dell):
  - Dec-2025: `BANPU S 31,900 @ cost 15.97860`
  - Jul-2026: `BANPUU B/F 31,900 (price 0.00)` + `BANPU IN 12,199`
  - Aug-2026: `BANPUU OUT 31,900 → C/F 0`; `BANPU 12,199 @ 14.50
    = 176,885.50 THB`; cash statement all 0.00 (C/F 0.47).
- Math checks: 31,900 × 0.38242 = 12,199.18 → 12,199 shares;
  cost basis carried pro-rata (~41.78/sh ≈ 15.97860 × 31,900 /
  12,199).

### Remaining gaps — verified, all app-side pulls

- **KTB WealthFolio**: newest gdrive PDF
  (`202609-KTBStatement_20260901_*`) still reads "Last updated
  30 April 2026" — needs a fresh pull in Krungthai NEXT.
- **KTB savings e-statement** also stops at
  `202604-Statement_27APR2026` (yearly on-request; collector
  already marks it stale).
- **TTB bank**: balances unknowable from email (TTB sends
  e-statements via TTB Touch only); `txns.db bank='ttb'` carries
  25 transfer rows from the prior dispatch's parser work.
- **TTB Wealth M007 series**: two holes — Jan–Jun 2026 missing
  entirely, Sep–Nov 2026 not yet uploaded; latest = 2026-08-31.
- **eToro**: zero hits in `gmail-bank.jsonl` / `txns.db` —
  holdings status needs Tony's confirmation.

### Changes (commit e14af11a5bb on dispatch branch)

- `experiments/portfolio-snapshot/live/cash_positions.py` — new
  `gaps[]` entry when the latest TTB M007 `as_of` is >45 days old
  ("newer M007s not on gdrive; download from TTB Wealth online").
  Fires on the next run (Aug-31 → 104d).
- `docs/ssot/jobs/lab/2026-12-13-cash-sources-verify.yml` — full
  runbook with statement-line evidence.

### Board state

- Progress + final comms posted to `cash-sources-verify`.
- Board request raised (`cash-summary-gaps-verified-banpuu-resolv-e15235`)
  covering the four app-side pulls; suggested = "all four".

## How to verify

- Run the collector on tony-dell (bank-harvest venv, repo
  checkout `~/CascadeProjects/chaba`) → `cash_summary.json`
  gains the TTB Wealth freshness gap; the page
  Education:My-Portfolio renders it under the cash table
  (`gaps[:4]`).
- BANPUU math: 31,900 × 0.38242 = 12,199 — matches the Aug-2026
  statement's BANPU C/F exactly.

lessons:
- TTB M007 PDFs on gdrive are `status=locked` in pdf-index.db —
  FTS has no text; decrypt via cash_positions `_fetch`/`_pdf_text`
  with the bank-harvest venv + ~/.config/secrets on tony-dell.
- Thai ticker reuse across amalgamations: BANPU→BANPUU (2026-07-17)
  →BANPU (2026-08-03) — same company, same share lineage; check
  SET delisting notices before assuming shares vanished.
- Amalgamation swaps book the NEW shares IN before the OLD shares
  OUT — a mid-event statement can briefly show both lines.
- board-api comms text is truncated ~500 chars — keep comms short,
  put detail in job notes.
