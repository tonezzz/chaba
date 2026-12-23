# VI rank-book pilot report — 2026-12-18

Card `vi-rank-pilot-300k-track`. Ledger `docs/reports/vi-rank-pilot-ledger.json`; sim leg `pit:rank` (docs/reports/edge-exhaust/vi-th-pit-book-costv2-2026-12-15.json).

## Setup

- Selection: 2026-09-30 top-quintile, 21 names EW; sim entered 2026-10-01, pilot entry is late by design (~2.5 months — forward edge test, not replication).
- Benchmark (primary): EW of the same 21 names, rebalanced at each quarterly score date.
- Benchmark (secondary): SET index (context only — the sim's bench is the PIT EW universe).
- Kill bar (pre-registered, no sentiment override): 2-3 consecutive quarters of bench deficit -> strategy dead, report and stop.
- Cost check: real fills vs sim COST_RT=0.4%/side (costv2 uses the per-name bps panel).

## Status: awaiting fills

0/21 holdings filled in the ledger. Tony records actual broker fills (entry_date, shares, price, cost) in the ledger; rerun `scripts/vi-rank-pilot.py report` after fills and marks exist.

## Sim reference (pit:rank, costv2 2026-12-15)

- total +36.4% vs PIT-EW bench -10.6% -> excess +47.0pp over 4.5y; Sharpe 0.48; maxDD -26.9%; cost drag 0.73pp/yr; quarter hit-rate 61%

Per-year book vs PIT-EW bench (sim):

| year | book | bench | excess | hit |
|---|---|---|---|---|
| 2022 | -2.5% | +3.9% | -6.4pp | n |
| 2023 | -12.9% | -15.8% | +2.9pp | Y |
| 2024 | +4.2% | -9.7% | +13.8pp | Y |
| 2025 | +11.2% | -13.2% | +24.3pp | Y |
| 2026 | +38.8% | +30.4% | +8.4pp | Y |

Last 6 sim quarters (pit:rank book / bench):

| from | to | book | bench | excess |
|---|---|---|---|---|
| 2025-06-30 | 2025-09-30 | +19.82% | +19.90% | -0.08pp |
| 2025-09-30 | 2026-01-05 | +1.30% | -3.11% | +4.41pp |
| 2026-01-05 | 2026-03-31 | +4.41% | +8.98% | -4.57pp |
| 2026-03-31 | 2026-06-30 | +12.67% | +13.39% | -0.72pp |
| 2026-06-30 | 2026-09-30 | +12.07% | +7.04% | +5.03pp |
| 2026-09-30 | 2026-12-14 | +3.97% | -2.12% | +6.08pp |

## Pilot book (ledger)

| sym | sector | target wt | status | notes |
|---|---|---|---|---|
| TOA.BK | CONMAT | 4.76% | pending_fill |  |
| MEGA.BK | COMM | 4.76% | pending_fill |  |
| PTTEP.BK | ENERG | 4.76% | pending_fill | lot ~20-25k THB exceeds EW slice |
| BH.BK | HELTH | 4.76% | pending_fill | lot exceeds EW slice |
| ICHI.BK | FOOD | 4.76% | pending_fill |  |
| TISCO.BK | BANK | 4.76% | pending_fill | lot exceeds EW slice |
| PRM.BK | TRANS | 4.76% | pending_fill |  |
| KBANK.BK | BANK | 4.76% | pending_fill | lot exceeds EW slice |
| OSP.BK | FOOD | 4.76% | pending_fill |  |
| AMATA.BK | PROP | 4.76% | pending_fill |  |
| BLA.BK | INSUR | 4.76% | pending_fill | Tony verdict 2026-12-15: reject — confirm whether still buying |
| BBL.BK | BANK | 4.76% | pending_fill | lot exceeds EW slice |
| BDMS.BK | HELTH | 4.76% | pending_fill |  |
| PR9.BK | HELTH | 4.76% | pending_fill |  |
| KTB.BK | BANK | 4.76% | pending_fill |  |
| HMPRO.BK | COMM | 4.76% | pending_fill |  |
| CHG.BK | HELTH | 4.76% | pending_fill |  |
| TTB.BK | BANK | 4.76% | pending_fill |  |
| ITC.BK | FOOD | 4.76% | pending_fill |  |
| ADVANC.BK | ICT | 4.76% | pending_fill | lot exceeds EW slice |
| AP.BK | PROP | 4.76% | pending_fill |  |

EW target = 4.76%/name; actual weights will be lumpy at 300k THB (1 lot = 100 sh; expensive names like ADVANC/KBANK/BBL/BH/PTTEP/TISCO exceed the EW slice). Record ACTUAL fills — the lumpy weighting is part of what Stage-1 measures.

## Rebalance mirror

Latest sim selection @ 2026-09-30: TOA, MEGA, PTTEP, BH, ICHI, TISCO, PRM, KBANK, OSP, AMATA, BLA, BBL, BDMS, PR9, KTB, HMPRO, CHG, TTB, ITC, ADVANC, AP
Next score date 2026-12-31: after quarter-end, re-run `scripts/vi-th-pit-book.py` on a host with the PIT caches (experiments/gold-thb-usd-causality/data/set_pit_stocks + data/vi-backtest), then `vi-rank-pilot.py rebalance --sim <new.json>` for the buy/sell list.

