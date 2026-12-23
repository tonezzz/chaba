# dispatch-outcome — royal-establishment-group-factor-study-a-59329d

## What was done

Built `scripts/royal-group-study.py` and produced the factor study
`docs/reports/royal-group-factor-2026-12-15.{md,json}` plus
`docs/reports/royal-establishment-group-map-2026-12-15.csv`.
OPS-2525 group registry was not merged, so the cluster was seeded
manually with confidence tags:

- **royal_direct** (CPB, high): SCB.BK, SCC.BK (The Siam Cement PCL =
  SCG group flagship), SCGP.BK (SCG Packaging sub)
- **royal_adjacent** (Chirathivat/Central, medium): BJC, CPN, CRC, CENTEL
- **state_establishment** (MOF/EGAT, high/medium): PTT family (PTT,
  PTTEP, PTTGC, GPSC, TOP, IRPC), EGCO, RATCH, AOT, KTB
- **watch** (low): BBL.BK
- 23 sector-matched private peers; honest n = 5 control groups →
  exploratory per spec.

## Results (vs matched peers)

- **H1 valuation premium — NOT SUPPORTED as uniform effect.** Pooled
  cluster EY 0.053 vs peers 0.092 looks premium-ish but is sector mix;
  within sectors sign flips (royal-adjacent property CPN/CRC rich:
  EY 0.050 vs 0.104, PB 2.82 vs 1.03; banks and energy cluster cheaper
  than peers). FY panel ratio swings 0.85→2.60→1.04 — cyclical, not
  a durable governance spread.
- **H2 lower risk — directionally SUPPORTED.** Cluster EW ann vol
  20.7% vs 22.7%, maxDD -58.4% vs -63.2%, beta 0.94 vs 1.06.
- **H3 political insulation — NOT SUPPORTED; opposite.** Cluster CAR <
  peer CAR on 6/8 events; worst at 2010 crackdown (-5.1pp), 2014 coup
  (-5.1pp), 2024 MFP dissolution (-3.4pp), Sretcha removal (-3.0pp) —
  royal/establishment names acted as political-stability proxies and
  sold off harder when stability was threatened.
- **H4 earnings quality — MIXED.** SCB is the smoothest name in the
  study (NI growth vol 0.06, 0 loss/decline yrs, consistency 15/15);
  KTB/BBL/CPN/PTT clean; state-energy cyclicals worst (IRPC 4/5 loss
  yrs, PTTGC 3/5). Forensic flags 12 vs 16 — mild cluster edge.

## Deliverables

- `docs/reports/royal-group-factor-2026-12-15.md` / `.json` — full
  matrices, per-FY PIT valuation panel, per-name risk/earnings tables,
  event CARs, verdict block.
- `docs/reports/royal-establishment-group-map-2026-12-15.csv` —
  cluster+peer map with tiers/confidence/notes.
- `scripts/royal-group-study.py` — reproducible (`--no-fetch` reuses
  caches).
- vi-assess drafts `docs/reports/assessments/<SYM>-2026-12-15.md` for
  all 17 cluster members + BBL watch name (SCB.BK, SCC.BK, SCGP.BK
  included; block 5 left for human verdict).

## Key data findings (matter beyond this card)

- **SET ticker reshuffle**: SET `SCG` is now Ratch Pathana Energy
  (~2.4 THB, RATCH sub) — Yahoo `SCG.BK` returns its profile/bars.
  The SCG group flagship (ex-Siam Cement, CPB largest shareholder)
  trades as `SCC` (~237 THB; Yahoo `SCC.BK` = 'The Siam Cement PCL').
  `SCGP.BK` = SCG Packaging (SCC subsidiary). Any code keyed on
  `SCG.BK` for the chemicals/cement group is reading the wrong company.
- Yahoo `.BK` adjclose misses share-consolidation jumps (PTTEP ×3,
  BTS ×20, CENTEL ×2) — script has `cleaned_adj()` backward-scaler.
- Yahoo fundamentals-timeseries caps at ~5 latest FYs (FY2021-25
  panel); broken feeds excluded via FUND_QA (BANPU, AOT, BTS, GULF).
- vi-assess SCGP draft initially pulled SCG.PCL? No — verified
  SCGP.BK = SCG Packaging; draft is correct as generated.

## Verification

- `python3 scripts/royal-group-study.py --no-fetch` regenerates the
  report deterministically from caches.
- Commit `0aa8ad1e3a2` on the dispatch worktree branch (not pushed).
- Card comms posted with summary + deliverable paths.

lessons:
- SET ticker reshuffles happen: `SCG.BK` on Yahoo is now Ratch Pathana Energy; the SCG group flagship is `SCC.BK` (The Siam Cement PCL) and `SCGP.BK` is its packaging sub — verify Yahoo longName against set.or.th before trusting a .BK symbol.
- Yahoo .BK adjclose series miss share-consolidation jumps (×2-×20) — backward-scale by raw/adj ratio discontinuities before computing returns.
- Yahoo fundamentals-timeseries endpoint returns only ~5 latest FYs regardless of window params — plan valuation panels around FY2021-25 or find another source.
- `vi-assess.py` live assetProfile fetch can return a different company's profile for broken tickers (SCG.BK → RATCH) — sanity-check generated Business blocks against known names.
- Peer-set construction matters: unsanitized corrupt bars inflated peer vol to 31% vs true ~22% — always QA per-name return series before group stats.
