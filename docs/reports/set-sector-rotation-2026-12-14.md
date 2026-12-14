# SET sector/group rotation eval — 2026-12-14

Card: `set-sector-rotation-eval-does-sector-mom-de7df9`
Tony directive 2026-12-14: evaluate sector rotation seriously — "maybe it
match global, maybe it match sector or group". Pilot eval before the
idea is forgotten. Market-level sibling of vi-mom-interact (which found
momentum useless *inside* the VI sleeve): here momentum is applied to
SECTORS/groups, not stocks.

Machine-readable artifact: `set-sector-rotation-2026-12-14.json` (same
directory). Eval code: `experiments/gold-thb-usd-causality/research/
set_sector_rotation.py`. Sector harvest: `live/fetch_set_sectors.py`.
Paper ledger: `live/set_sector_paper.py`.

## Verdict (up front)

**H1 sector momentum: WEAK-POSITIVE.** Fine-level (SET industry-group,
~15 usable groups) trailing momentum predicts next-month group returns:
best cells t≈2.0–2.2 gross, hit ~59–60%, positive in 13–15 of 20 years.
Coarse level (~7 super-sectors) is weaker. Survives 0.15% cost but not
by much — this is a real-but-modest effect, not a money printer.

**H2 global vs sector: YES, market regime adds a lot of signal.** The
spread is strongly conditioned on the SET trend: with trailing-6m SET
momentum > 0 the fine mom12 spread is +17.4%/yr (t=3.84, hit 65.7%);
with it ≤ 0 the same signal is −5.3%/yr. Sector momentum is a
bull-market phenomenon on SET — "maybe it match global" is confirmed:
trade it only when the market agrees. Cross-sectionally demeaned
(benchmark-removed) momentum is essentially unchanged → the signal is
sector-specific rotation, not a repackaged market bet.

**H3 granularity: FINE wins.** The ~15-group level beats the ~7-group
level on hit rate and t at every lookback (e.g. mom1: t 2.23 vs 1.46;
mom12: 1.93 vs 1.61). Finer classification carries more cross-sectional
dispersion to exploit. Caveat: fine groups average only ~5.6 member
stocks — group returns are noisy.

**H4 linkage/cluster (SYNTEC thesis generalized): NOT SUPPORTED.**
Cross-group lead-lag correlation is 0.0995 (fine) / 0.1526 (coarse) —
but the mechanical expectation from own-momentum × contemporaneous
correlation is 0.073 / 0.117. Observed is only ~1.3× baseline: most of
the apparent lead-lag is arithmetic, not leaders pulling followers.
Within-industry co-movement (0.550) ≈ between-industry (0.522) — no
meaningful cluster structure beyond the market factor.

**Ledger decision: WIRED (pilot, mark-only).**
`live/set_sector_paper.py` tracks fine-sector mom12 top-tercile EW with
the trailing-6m SET regime gate. In-sample 2007→2026-12: +358% total,
CAGR 7.97%, Sharpe 0.55, maxDD −44%, invested 137/239 months — vs SET
buy-hold +112% (~4.4% CAGR) and EW-all-PIT +49%. Ledger:
`~/set-eval/paper/ledger_sector_sector-mom12_mom12_regime6m.csv` +
`summary_sector_sector-mom12_mom12_regime6m.json` on tony-dell. Treat as
hypothesis-generating: the gate was selected on this same window, so the
ledger's job is forward OOS evidence. Rerun monthly.

## Method

- Universe: union of SET50+SET100 PIT members
  (`set_constituents_pit.csv`, back to 2005 — no survivorship bias in
  membership). 288 symbols have price files; 280 have sector
  classification.
- Prices: `data/set_pit_stocks/<T>.csv` (siamchart EOD archive; delisted
  names present until delisting). Eligibility at each month-end: index
  member AND raw price row within 45 days (same liveness gate as
  `set_pit_factor_paper.py`). Delisting terminal return not modeled —
  dead names drop out of the EW mean (mild survivorship tilt upward,
  disclosed).
- Month-ends = last *trading* day per month on the SET calendar —
  deliberately NOT `resample("ME").last()` (known pitfall: that yields
  calendar month-end labels).
- Group return = equal-weight mean of eligible member monthly returns;
  group needs ≥2 members. Two classification levels from
  `stock_overview` API: `sector` code = fine (~28 codes, 15 with enough
  history), `industry` code = coarse (9 codes, 7 usable).
- Sorts: at each month-end rank groups by trailing L-month compounded
  return (L ∈ {1,3,6,12}), long top tercile / short bottom tercile.
  Walk-forward only; no fitted parameters beyond the hypothesis
  lookbacks. Cost 0.15% × turnover on tradeable variants.
- Classification is a **current snapshot** (`set_pit_sectors.csv`,
  harvested 2026-12-14 via `live/fetch_set_sectors.py`): 280/323 PIT
  symbols classified; the 43 UNKNOWNs are mostly delisted names the API
  no longer serves — they are excluded, biasing early-period coverage
  toward survivors. SET reclassifies rarely, so snapshot error is small.

## Results — H1/H3 momentum sorts (239 months, 2007-01 → 2026-12)

Gross top-tercile-minus-bottom-tercile next-month spread, annualized;
hit = fraction of months spread > 0; t = mean/se.

| level | lookback | n | ann% | hit | t | net-of-cost ann% | long-only CAGR% |
|---|---|---|---|---|---|---|---|
| coarse | 1m | 239 | 4.52 | 0.561 | 1.46 | −0.36 | 2.05 |
| coarse | 3m | 239 | 1.83 | 0.506 | 0.55 | −1.04 | 1.78 |
| coarse | 6m | 239 | 4.63 | 0.548 | 1.28 | 2.58 | 4.46 |
| coarse | 12m | 239 | 5.98 | 0.569 | 1.61 | 4.49 | 4.65 |
| fine   | 1m | 239 | 7.56 | 0.594 | 2.23 | 2.87 | 5.07 |
| fine   | 3m | 239 | 6.32 | 0.603 | 1.98 | 3.63 | 6.48 |
| fine   | 6m | 239 | 3.84 | 0.569 | 1.05 | 1.93 | 5.12 |
| fine   | 12m | 239 | 7.72 | 0.590 | 1.93 | 6.46 | 7.57 |

Per-year consistency (fine mom12 spread): positive in 14/20 years;
worst year sum in JSON `per_year_sum_pct`. Multiple-testing honesty:
16 sort cells tested; best gross t ≈ 2.2 is marginal under a Bonferroni
lens (~2.7 needed) — treat individual cells as suggestive; the *pattern*
(fine > coarse, short & long lookbacks both positive, regime interaction
below) is the evidence, not any single cell.

## Results — H2 market regime (fine level)

Spread conditioned on SET market state. `up/down` = realized next-month
SET return sign (descriptive); `upT6m/downT6m` = SET trailing-6m return
at rebalance > 0 / ≤ 0 (**tradeable** filter).

| lookback | all ann% (t) | up ann% | down ann% | upT6m ann% (t) | downT6m ann% (t) |
|---|---|---|---|---|---|
| mom1  | 7.56 (2.23) | 6.12 | 9.45 | 14.87 (3.55) | −2.27 (−0.41) |
| mom3  | 6.32 (1.98) | 3.34 | 10.24 | 13.39 (3.60) | −3.18 (−0.58) |
| mom6  | 3.84 (1.05) | −1.27 | 10.60 | 11.92 (2.85) | −7.00 (−1.11) |
| mom12 | 7.72 (1.93) | 4.92 | 11.41 | 17.40 (3.84) | −5.29 (−0.76) |

Demeaned (cross-sectionally market-removed) momentum spreads are
statistically identical to raw → the rotation signal is not a disguised
market-direction bet; the regime interaction is a genuine conditioner
(momentum crashes when the market trend breaks — classic momentum
crash signature).

## Results — H4 lead-lag / cluster

| level | mean lead-lag corr | contemp corr | own autocorr | mechanical expectation | frac pairs > 0 |
|---|---|---|---|---|---|
| fine (15 grp) | 0.0995 | 0.5384 | 0.1304 | 0.0730 | 0.914 |
| coarse (7 grp) | 0.1526 | 0.7015 | 0.1650 | 0.1171 | 1.000 |

Observed lead-lag exceeds the own-momentum × co-movement baseline by
only ~0.02–0.04 — within noise for ~200 pairs. No evidence that a
leader group pulls followers next month beyond what its own momentum +
market co-movement mechanically produces. Within- vs between-industry
contemporaneous correlation: 0.550 vs 0.522 (n=21 vs 141 pairs) —
clusters exist but are weak relative to the common market factor.

## Benchmarks (same window)

- SET index buy-hold: +117.8% total (~4.4% CAGR, 2007-01 → 2026-12)
- EW all PIT members (sector-blind): +45.9%
- Existing mom6 stock-level factor (set_pit_factor_paper family):
  separate ledger series; sector rotation is a different, coarser
  expression of the same momentum premium.

## Caveats

1. Sector classification is a current snapshot; delisted/renamed names
   (43 UNKNOWNs) drop out — early years lean on survivors.
2. Group EW returns are noisy (~5.6 stocks/group fine level); a real
   implementation would need stock-level aggregation or sector ETFs
   (SET sector ETFs are thin — capacity is a real constraint).
3. The regime6m gate was discovered in this window — in-sample
   selection bias applies to the gated numbers; the ungated fine mom12
   (net 6.46%/yr spread, LO CAGR 7.57%) is the cleaner claim.
4. Terminal delisting returns are not modeled (names drop at last
   price) — mild upward bias in all stock-level aggregates.
5. Prices are raw closes; splits are not adjusted (same convention as
   factor_test.py / set_pit_factor_paper.py).

## Reproduce

```
# on tony-dell, exec checkout ~/CascadeProjects/chaba
cd experiments/gold-thb-usd-causality
# 1) sector map (one-time, resumable; playwright+xvfb for Incapsula)
xvfb-run -a .venv/bin/python live/fetch_set_sectors.py
# 2) eval
.venv/bin/python research/set_sector_rotation.py --from 2007-01-01 \
    --out /tmp/set-sector-rotation
# 3) paper ledger (rerun monthly for forward OOS)
.venv/bin/python live/set_sector_paper.py --from 2007-01-01 \
    --tag sector-mom12 --regime6m
```
