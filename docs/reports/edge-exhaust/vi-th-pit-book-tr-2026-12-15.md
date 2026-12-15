# VI-TH book-level PIT backtest — edge-exhaustion (2026-12-15)

Simulates the live `vi-paper.py` selector (score gate + MOS gate, top-quintile fallback, equal-weight, quarterly, COST_RT=0.4% on one-side turnover) on two TH universes: **current80** (today's siamchart turnover top-80 applied historically — the live book's survivorship-biased universe) and **pit** (per-date SET50/SET100 members ∪ PIT top-80 trailing-turnover from `set_pit_stocks`, delisted names included). Two scorer semantics run on both: **v1abs** (vi-score.py absolute score+IV on PIT fundamentals) and **rank** (vi-backtest.py percentile-rank score). Prices are a **total-return index**: Yahoo adjclose daily returns where the bar cache has real adjusted coverage, raw-close returns + flat 4%/yr dividend proxy elsewhere (delisted/PIT-only names, pre-coverage heads). Selections are identical to the raw run — only mark-to-market returns change. See the coverage section for exactly which names/dates rely on the proxy. See `scripts/vi-th-pit-book.py` docstring for full method.

## Canonical book sim (gate=60, MOS=0.77)

| leg | scorer | total | bench | excess | CAGR | Sharpe | maxDD | turnover/rebal | cost drag pp/yr | q-hit% | rules |
|---|---|---|---|---|---|---|---|---|---|---|---|
| current80:rank | +56.6% | +29.5% | +27.1% | +10.6% | 0.68 | -27.5% | +30.8% | 0.5 | +50.0% | gate:8,top-quintile:10 |
| current80:v1abs | +61.8% | +29.5% | +32.2% | +11.4% | 0.70 | -25.9% | +34.2% | 0.6 | +61.1% | gate:11,top-quintile:7 |
| pit:rank | +36.4% | -10.6% | +47.0% | +7.2% | 0.48 | -26.9% | +45.9% | 0.7 | +61.1% | gate:12,top-quintile:6 |
| pit:v1abs | -0.2% | -10.6% | +10.4% | -0.0% | 0.09 | -47.2% | +33.5% | 0.4 | +72.2% | gate:14,top-quintile:4 |

## Per-year absolute book vs bench (canonical sims)

cell = book% / bench%; * = book beat bench that year

| leg:scorer | 2022 | 2023 | 2024 | 2025 | 2026 |
|---|---|---|---|---|---|
| current80:rank | +5.4%/+9.2% | -10.8%/-10.0% | +8.9%/+1.8%* | +9.0%/-9.1%* | +40.4%/+42.3% |
| current80:v1abs | +7.1%/+9.2% | -3.4%/-10.0%* | -3.3%/+1.8% | +18.8%/-9.1%* | +36.2%/+42.3% |
| pit:rank | -2.5%/+3.9% | -12.9%/-15.8%* | +4.2%/-9.7%* | +11.2%/-13.2%* | +38.8%/+30.4%* |
| pit:v1abs | -7.2%/+3.9% | -10.1%/-15.8%* | -17.5%/-9.7% | +7.8%/-13.2%* | +34.5%/+30.4%* |

## Per-year excess (book − bench, pp shown as %)

| leg:scorer | 2022 | 2023 | 2024 | 2025 | 2026 |
|---|---|---|---|---|---|
| current80:rank | -3.9% | -0.8% | +7.1% * | +18.1% * | -1.9% |
| current80:v1abs | -2.2% | +6.6% * | -5.1% | +27.9% * | -6.1% |
| pit:rank | -6.4% | +2.9% * | +13.8% * | +24.3% * | +8.4% * |
| pit:v1abs | -11.1% | +5.7% * | -7.9% | +21.0% * | +4.2% * |

(* = book beat bench that year; excess shown)

## Survivorship bound

| scorer | current80 excess | pit excess | bound (pp) | abs-ret gap (pp) |
|---|---|---|---|---|
| v1abs | +32.2% | +10.4% | 21.8 | 62.0 |
| rank | +27.1% | +47.0% | -19.9 | 20.2 |

Bound = current80 excess − pit excess (total-return pp over the window). Positive = the insample universe flattered the book vs the PIT universe. abs-ret gap = current80 book total return − pit book total return (same scorer) — how much of the headline P&L is universe composition, not selection (for rank the leg-relative scoring also shifts which names get picked, so its gap mixes both effects).

## Total-return coverage (price-mode=tr)

Per-symbol return source over the union scored universe (n_valid = trading days inside the raw PIT window; n_adj = days priced by Yahoo adjclose; n_proxy = days fell back to raw close + flat dividend proxy).

| source | symbols |
|---|---|
| proxy | 16 |
| yahoo-adj | 130 |
| yahoo-adj+proxy | 3 |

Symbols without full Yahoo adjclose coverage (the documented gap — uncovered days carry the flat 4%/yr proxy; n_selections>0 means the name was actually held by a canonical book, otherwise it only affects the EW bench):

| sym | src | selections | valid days | adj days | proxy days | adj window |
|---|---|---|---|---|---|---|
| AAV | proxy | 0 | 1199 | 0 | 1198 | — |
| BYD | proxy | 0 | 1199 | 0 | 1198 | — |
| JTS | proxy | 0 | 1199 | 0 | 1198 | — |
| MONO | proxy | 0 | 1199 | 0 | 1198 | — |
| NEX | proxy | 0 | 1199 | 0 | 1198 | — |
| THCOM | proxy | 0 | 1148 | 0 | 1147 | — |
| BPP | proxy | 0 | 1100 | 0 | 1099 | — |
| KEX | proxy | 0 | 918 | 0 | 917 | — |
| SABUY | proxy | 0 | 822 | 0 | 821 | — |
| TIDLOR | yahoo-adj+proxy | 0 | 1199 | 381 | 817 | 2025-05-16..2026-12-15 |
| GULF | yahoo-adj+proxy | 0 | 1199 | 406 | 792 | 2025-04-03..2026-12-15 |
| INTUCH | proxy | 0 | 783 | 0 | 782 | — |
| STEC | proxy | 0 | 685 | 0 | 684 | — |
| STARK | proxy | 0 | 647 | 0 | 646 | — |
| BSRC | proxy | 0 | 500 | 0 | 499 | — |
| ESSO | proxy | 0 | 457 | 0 | 456 | — |
| MAKRO | proxy | 0 | 354 | 0 | 353 | — |
| DTAC | proxy | 0 | 275 | 0 | 274 | — |
| SCB | yahoo-adj+proxy | 5 | 1199 | 1127 | 71 | 2022-04-20..2026-12-15 |

## Delta vs baseline run

Baseline: `docs/reports/edge-exhaust/vi-th-pit-book-raw-2026-12-15.json` (generated 2026-12-15). Δ = this run − baseline.

Canonical cells, baseline vs this run (side-by-side):

| cell | base total | run total | base excess | run excess | base Sharpe | run Sharpe | base maxDD | run maxDD |
|---|---|---|---|---|---|---|---|---|
| current80:rank | +21.1% | +56.6% | +13.6% | +27.1% | 0.34 | 0.68 | -30.7% | -27.5% |
| current80:v1abs | +27.2% | +61.8% | +19.7% | +32.2% | 0.39 | 0.70 | -32.6% | -25.9% |
| pit:rank | +7.5% | +36.4% | +33.2% | +47.0% | 0.18 | 0.48 | -36.0% | -26.9% |
| pit:v1abs | -22.2% | -0.2% | +3.5% | +10.4% | -0.21 | 0.09 | -55.2% | -47.2% |

Per-metric detail:

| cell | metric | baseline | this run | Δ |
|---|---|---|---|---|
| current80:rank | total_ret | +21.1% | +56.6% | +35.6% |
| current80:rank | bench_ret | +7.4% | +29.5% | +22.1% |
| current80:rank | excess | +13.6% | +27.1% | +13.5% |
| current80:rank | cagr | +4.4% | +10.6% | +6.2% |
| current80:rank | sharpe | 0.34 | 0.68 | 0.34 |
| current80:rank | maxdd | -30.7% | -27.5% | +3.2% |
| current80:v1abs | total_ret | +27.2% | +61.8% | +34.6% |
| current80:v1abs | bench_ret | +7.4% | +29.5% | +22.1% |
| current80:v1abs | excess | +19.7% | +32.2% | +12.5% |
| current80:v1abs | cagr | +5.5% | +11.4% | +5.9% |
| current80:v1abs | sharpe | 0.39 | 0.70 | 0.31 |
| current80:v1abs | maxdd | -32.6% | -25.9% | +6.7% |
| pit:rank | total_ret | +7.5% | +36.4% | +28.9% |
| pit:rank | bench_ret | -25.7% | -10.6% | +15.1% |
| pit:rank | excess | +33.2% | +47.0% | +13.8% |
| pit:rank | cagr | +1.6% | +7.2% | +5.6% |
| pit:rank | sharpe | 0.18 | 0.48 | 0.29 |
| pit:rank | maxdd | -36.0% | -26.9% | +9.1% |
| pit:v1abs | total_ret | -22.2% | -0.2% | +22.0% |
| pit:v1abs | bench_ret | -25.7% | -10.6% | +15.1% |
| pit:v1abs | excess | +3.5% | +10.4% | +6.9% |
| pit:v1abs | cagr | -5.5% | -0.0% | +5.4% |
| pit:v1abs | sharpe | -0.21 | 0.09 | 0.30 |
| pit:v1abs | maxdd | -55.2% | -47.2% | +7.9% |

Grid (PIT leg) excess deltas: mean +9.8% (32 cells), max |Δ| +20.3%; canonical-cell Δ: rank +13.8%; v1abs +6.9%

## Parameter audit — PIT universe grid (excess vs EW bench)

### scorer=rank

| gate \ mos | 0.70 | 0.77 | 0.85 | none |
|---|---|---|---|---|
| 55 | +5.1% | +16.8% | +51.2% | +24.7% |
| 60 | -0.4% | +47.0% | +79.4% | +26.1% |
| 65 | +33.5% | +17.8% | +26.6% | +46.0% |
| 70 | +33.5% | +33.5% | +33.5% | +22.3% |

### scorer=v1abs

| gate \ mos | 0.70 | 0.77 | 0.85 | none |
|---|---|---|---|---|
| 55 | -11.7% | -1.0% | +17.4% | +13.9% |
| 60 | -15.1% | +10.4% | +28.9% | +17.9% |
| 65 | +10.8% | +15.2% | +26.5% | +7.0% |
| 70 | +26.2% | +47.2% | +71.8% | +13.1% |

Canonical cell = gate 60 / mos 0.77. A canonical value that is a local spike vs its neighbours suggests in-sample parameter selection.

### Parameter position within the PIT grid

| scorer | canonical excess | rank (of n) | grid max? | grid median excess |
|---|---|---|---|---|
| rank | +47.0% | 3/16 | no | +30.0% |
| v1abs | +10.4% | 12/16 | no | +14.6% |

## Verdict vs live kill/promotion bars

vi-paper.py kill criteria: (a) two consecutive refreshes where the paper book trails the EW scored-universe bench; (b) live score-vs-forward Spearman <= 0 for 2+ refreshes. PROMO_* bars govern shadow variants racing the live selector on the live (biased) universe — this PIT study does not enter that race; it bounds how much of the live book's measured edge is a universe artifact.

| leg | trailing trail-qtrs | q-hit% | book-level kill signal |
|---|---|---|---|
| current80:rank | 0 | +50.0% | no |
| current80:v1abs | 1 | +61.1% | no |
| pit:rank | 0 | +61.1% | no |
| pit:v1abs | 0 | +72.2% | no |

The Spearman criterion is IC-level and is not simulated here — see `vi-backtest-2026-12-13` for the 2025 decay evidence and the live ledger for the running streak. The trailing-streak column approximates criterion (a) at quarterly granularity on the PIT universe.

### Bottom line

- PIT-universe canonical book: v1abs excess +10.4% (abs -0.2%, Sharpe 0.09, maxDD -47.2%); rank excess +47.0% (abs +36.4%, Sharpe 0.48, maxDD -26.9%).
- Survivorship bound on excess: v1abs 21.8pp, rank -19.9pp; absolute-return gap (current80 book − pit book): v1abs 62.0pp, rank 20.2pp.
- Read: a positive bound means the insample current-80 universe flattered measured excess; the absolute gap shows how much of the live book's headline return is universe composition rather than selection skill. Both PIT legs beat their own honest benches at the canonical cell, so the PIT universe alone does not trip the book-level kill criterion.
- TR-vs-raw: total-return marking lifts every canonical cell's absolute return AND excess — the selector tilts toward dividend payers, so raw closes understated the book more than the bench. Excess deltas: current80:rank +13.5%, current80:v1abs +12.5%, pit:rank +13.8%, pit:v1abs +6.9%. See the delta + coverage sections for the exact assumption surface (the flat proxy touches bench names and pre-coverage head days; selected names off full adj coverage: SCB(71d)).

## Method & caveats

- Score dates: quarter-ends 2022-06-30..2026-09-30; entry at first trading day on/after (signal-close). Fundamentals: Yahoo annual timeseries, FY usable after 150d publication lag. Universe membership/turnover strictly PIT.
- Prices: total-return index — Yahoo adjclose returns where the bar cache has real adjusted coverage, raw close + flat 4%/yr dividend proxy elsewhere (see coverage table for the exact names/days). Delist freeze kept: TR returns stop at each symbol's last raw PIT row.
- Delist convention: series end -> freeze at last close until next rebalance (no terminal haircut).
- PIT universe pool = historical SET50/SET100 members only (MAI/never-indexed names absent from set_pit_stocks).
- Fundamentals availability is still current-state: Yahoo serves no data for long-delisted names, so PIT-only names that died before ~2021-22 largely can't be scored — the PIT bound is therefore a LOWER bound on true survivorship bias.
- v1abs approximations vs live vi-score.py: insiders neutral 0.3; 5y-div-yield proxied by div_consistency>0; margin-CV uses timeseries values live v1 lacks; FCF-depth yrs proxied by NI-year count.
- Rank scores are computed within each leg's own candidate set per date (matches vi-backtest's within-universe ranking).
