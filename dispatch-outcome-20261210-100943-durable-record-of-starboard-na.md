# Dispatch outcome — starboard-financial-record (2026-12-10)

## What changed

- **`docs/reports/starboard-financial-record-2026-12-10.md`** (new, committed
  on `dispatch/20261210-100943-durable-record-of-starboard-na`, commit
  967fbd1909c) — canonical durable record of all Starboard/Natural Corp
  money flows 2013–2025: invoice-received ledger (quantified subtotal
  THB 690,232.50 vs estimated 640k–800k), resolved INV.15.20 payment
  chain, gear-order payment table, related outbound flows, open items.
- **Wiki:** published `Reports:Starboard-Financial-Record` via board-api
  `/publish` sink `wiki-reports` — pageid 467, revid 1315, event
  `evt-806079b63c99661b` (idempotency key
  `starboard-financial-record-2026-12-10-v1`). Member-facing mirror of the
  repo doc; canonical copy stays in the repo per ssot.reports.yml.

## What was found / verified

Prior dispatches (card comms 2026-12-07) had already resolved the
INV.15.20 discrepancy and the boom resale. This run added the missing
durable artifact plus a `txns.db` (OPS-2063, tony-dell `~/bank-harvest/`)
cross-check:

- **Verified [bank]:** 2015-08-29 debit THB 280,475 → "_SHOP Patis
  Waiwong (P'Pop)"; gear outflows — 8,277 duty (2025-01-24), 6,766.01 OIA
  air broker (2025-02-04), Tiki Corp 76,510.19 + 47,000 (iSonic boards) +
  33,448.79 + 2,341.41, APX Logistics 26,750 (2025-04-29); resale credit
  28,000 ← Somdej Mitprapari (2025-05-13).
- **New finding:** Tiki Corp payment THB 123,060.34 on 2025-11-03 —
  unclassified; including it brings bank-verified gear-window outflows to
  THB 324,153.74, within ~THB 4,002 of the mail-based landed cost
  THB 328,156. Flagged as open item, not asserted.
- **Coverage gap documented:** txns.db has ~zero inbound credits before
  2021 (alert feed captured debits only) and zero Starboard-counterparty
  credits ever — the 2013–2020 income side is mail-evidence-only, which
  is exactly why this record needed to exist.
- **Context flows:** Tony paid Taco Import Export ~THB 252,398 across
  8 transfers 2013–2015 (bidirectional money flows with the same group).

## How to verify

- Repo doc: `docs/reports/starboard-financial-record-2026-12-10.md`.
- Wiki: https://wiki.h3.gizmo-thailand.com/index.php?title=Reports:Starboard-Financial-Record (member login required).
- Bank rows: `ssh tony-dell 'python3 ~/bank-harvest/bank-tx.py sql "SELECT … FROM txns WHERE counterparty LIKE '%TIKI%'"'`.
- Card comms carry the summary; dispatcher moves card to review.

## Open items (recorded in doc §5)

Unitemized 2018 hosting run + INV.18.029 amount; Nov-2025 Tiki payment
classification; Chirawat 2025-09-21 credit attribution.

lessons:
- board-api `/publish` requires `from` in body matching ACTORS or JOB_FROM_RE (`devin` works); wiki creds stay on idc03 — never try MediaWiki login from a dispatch host.
- `txns.db` schema uses `posted_date`/`counterparty`/`credit`/`debit`, one statement per `sql` call, and pre-2021 coverage is debit-alerts-only — inbound income is unverifiable there.
- KBank alert+statement rows double-count the same transfer under different counterparty labels; dedupe by date+amount before summing.
- Reports: wiki namespace is Lockdown-protected — anonymous API gives page metadata (exists/missing/length) but not content; existence probes still work.
