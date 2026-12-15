# VI-TH book-level PIT backtest — edge-exhaustion (2026-12-15)

Simulates the live `vi-paper.py` selector (score gate + MOS gate, top-quintile fallback, equal-weight, quarterly, COST_RT=0.4% on one-side turnover) on two TH universes: **current80** (today's siamchart turnover top-80 applied historically — the live book's survivorship-biased universe) and **pit** (per-date SET50/SET100 members ∪ PIT top-80 trailing-turnover from `set_pit_stocks`, delisted names included). Two scorer semantics run on both: **v1abs** (vi-score.py absolute score+IV on PIT fundamentals) and **rank** (vi-backtest.py percentile-rank score). Prices are raw siamchart closes — dividends/splits not adjusted (understates levels equally on both legs). See `scripts/vi-th-pit-book.py` docstring for full method.

## Canonical book sim (gate=60, MOS=0.77)

| leg | scorer | total | bench | excess | CAGR | Sharpe | maxDD | turnover/rebal | cost drag pp/yr | q-hit% | rules |
|---|---|---|---|---|---|---|---|---|---|---|---|
| current80:rank | +21.1% | +7.6% | +13.5% | +4.4% | 0.34 | -30.7% | +30.9% | 0.5 | +44.4% | gate:8,top-quintile:10 |
| current80:v1abs | +27.2% | +7.6% | +19.6% | +5.5% | 0.39 | -32.6% | +34.3% | 0.6 | +55.6% | gate:11,top-quintile:7 |
| pit:rank | +7.2% | -25.6% | +32.8% | +1.6% | 0.18 | -36.0% | +46.1% | 0.6 | +55.6% | gate:12,top-quintile:6 |
| pit:v1abs | -22.2% | -25.6% | +3.4% | -5.5% | -0.21 | -55.2% | +33.7% | 0.4 | +66.7% | gate:14,top-quintile:4 |

## Per-year absolute book vs bench (canonical sims)

cell = book% / bench%; * = book beat bench that year

| leg:scorer | 2022 | 2023 | 2024 | 2025 | 2026 |
|---|---|---|---|---|---|
| current80:rank | +1.1%/+7.6% | -14.9%/-14.6% | +3.6%/-1.6%* | +2.2%/-13.8%* | +32.7%/+38.1% |
| current80:v1abs | +3.6%/+7.6% | -6.5%/-14.6%* | -8.6%/-1.6% | +12.4%/-13.8%* | +27.9%/+38.1% |
| pit:rank | -6.2%/+2.3% | -16.6%/-19.7%* | -1.1%/-12.9%* | +5.1%/-17.6%* | +31.9%/+26.1%* |
| pit:v1abs | -10.9%/+2.3% | -14.2%/-19.7%* | -22.0%/-12.9% | +2.8%/-17.6%* | +26.8%/+26.1%* |

## Per-year excess (book − bench, pp shown as %)

| leg:scorer | 2022 | 2023 | 2024 | 2025 | 2026 |
|---|---|---|---|---|---|
| current80:rank | -6.5% | -0.2% | +5.2% * | +16.1% * | -5.4% |
| current80:v1abs | -4.0% | +8.1% * | -7.1% | +26.3% * | -10.3% |
| pit:rank | -8.5% | +3.1% * | +11.8% * | +22.7% * | +5.7% * |
| pit:v1abs | -13.3% | +5.5% * | -9.1% | +20.4% * | +0.6% * |

(* = book beat bench that year; excess shown)

## Survivorship bound

| scorer | current80 excess | pit excess | bound (pp) | abs-ret gap (pp) |
|---|---|---|---|---|
| v1abs | +19.6% | +3.4% | 16.2 | 49.4 |
| rank | +13.5% | +32.8% | -19.4 | 13.8 |

Bound = current80 excess − pit excess (total-return pp over the window). Positive = the insample universe flattered the book vs the PIT universe. abs-ret gap = current80 book total return − pit book total return (same scorer) — how much of the headline P&L is universe composition, not selection (for rank the leg-relative scoring also shifts which names get picked, so its gap mixes both effects).

## Parameter audit — PIT universe grid (excess vs EW bench)

### scorer=rank

| gate \ mos | 0.70 | 0.77 | 0.85 | none |
|---|---|---|---|---|
| 55 | -2.3% | +6.5% | +34.1% | +16.9% |
| 60 | -4.5% | +32.8% | +64.8% | +17.2% |
| 65 | +22.0% | +8.5% | +16.0% | +29.7% |
| 70 | +22.0% | +22.0% | +22.0% | +10.3% |

### scorer=v1abs

| gate \ mos | 0.70 | 0.77 | 0.85 | none |
|---|---|---|---|---|
| 55 | -15.1% | -5.5% | +8.3% | +9.0% |
| 60 | -18.1% | +3.4% | +16.7% | +11.1% |
| 65 | +3.3% | +7.7% | +15.1% | +2.0% |
| 70 | +15.9% | +32.9% | +51.4% | +6.4% |

Canonical cell = gate 60 / mos 0.77. A canonical value that is a local spike vs its neighbours suggests in-sample parameter selection.

### Parameter position within the PIT grid

| scorer | canonical excess | rank (of n) | grid max? | grid median excess |
|---|---|---|---|---|
| rank | +32.8% | 3/16 | no | +19.6% |
| v1abs | +3.4% | 11/16 | no | +8.0% |

## Verdict vs live kill/promotion bars

vi-paper.py kill criteria: (a) two consecutive refreshes where the paper book trails the EW scored-universe bench; (b) live score-vs-forward Spearman <= 0 for 2+ refreshes. PROMO_* bars govern shadow variants racing the live selector on the live (biased) universe — this PIT study does not enter that race; it bounds how much of the live book's measured edge is a universe artifact.

| leg | trailing trail-qtrs | q-hit% | book-level kill signal |
|---|---|---|---|
| current80:rank | 0 | +44.4% | no |
| current80:v1abs | 3 | +55.6% | YES |
| pit:rank | 0 | +55.6% | no |
| pit:v1abs | 0 | +66.7% | no |

The Spearman criterion is IC-level and is not simulated here — see `vi-backtest-2026-12-13` for the 2025 decay evidence and the live ledger for the running streak. The trailing-streak column approximates criterion (a) at quarterly granularity on the PIT universe.

### Bottom line

- PIT-universe canonical book: v1abs excess +3.4% (abs -22.2%, Sharpe -0.21, maxDD -55.2%); rank excess +32.8% (abs +7.2%, Sharpe 0.18, maxDD -36.0%).
- Survivorship bound on excess: v1abs 16.2pp, rank -19.4pp; absolute-return gap (current80 book − pit book): v1abs 49.4pp, rank 13.8pp.
- Read: a positive bound means the insample current-80 universe flattered measured excess; the absolute gap shows how much of the live book's headline return is universe composition rather than selection skill. Both PIT legs still beat their own honest benches at the canonical cell, so the PIT universe alone does not trip the book-level kill criterion — but two cautions: (i) the live-analog leg (current80:v1abs) shows a multi-quarter trailing bench deficit (see kill table — criterion (a) territory if it persists at refresh granularity), and (ii) the live scorer's (v1abs) PIT margin is thin with negative absolute return — its measured edge is substantially a universe artifact.

## Method & caveats

- Score dates: quarter-ends 2022-06-30..2026-09-30; entry at first trading day on/after (signal-close). Fundamentals: Yahoo annual timeseries, FY usable after 150d publication lag. Universe membership/turnover strictly PIT.
- Prices: raw siamchart closes, no dividend/split adjustment -> levels understated ~TH div yield on BOTH legs; the survivorship bound (a difference) is robust to this.
- Delist convention: series end -> freeze at last close until next rebalance (no terminal haircut).
- PIT universe pool = historical SET50/SET100 members only (MAI/never-indexed names absent from set_pit_stocks).
- Fundamentals availability is still current-state: Yahoo serves no data for long-delisted names, so PIT-only names that died before ~2021-22 largely can't be scored — the PIT bound is therefore a LOWER bound on true survivorship bias.
- v1abs approximations vs live vi-score.py: insiders neutral 0.3; 5y-div-yield proxied by div_consistency>0; margin-CV uses timeseries values live v1 lacks; FCF-depth yrs proxied by NI-year count.
- Rank scores are computed within each leg's own candidate set per date (matches vi-backtest's within-universe ranking).
