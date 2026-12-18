# SET flat-regime defensive sleeve eval — 2026-12-18

Card: `flat-regime-allocation-what-should-the-b-8ba588` (OPS-2623)
Question: the regime6m gate keeps sector-mom12 flat ~43% of months
(102/239). During FLAT the book holds literal cash — is a defensive
sleeve leaving return on the table?

Machine-readable artifact: `set-flat-regime-defensive.json` (same
directory). Per-month sleeve returns:
`flat-regime-sleeve-returns.csv`. Harvested external inputs:
`inputs/` (BoT policy-rate + T-bill tables, 1DIV total-return index).
Eval code: `experiments/gold-thb-usd-causality/research/
set_flat_regime_defensive.py`. Paper overlay flag:
`live/set_sector_paper.py --flat-sleeve`.

## Verdict (up front)

**A defensive sleeve DOES beat flat cash — and it's not close. Gold
wins; everything else is noise or worse.**

Composite = gated sector-mom12 book + candidate held at 100% during
the 102 flat months, 0.15% × |Δw| cost on every weight change
(including flat-leg boundary crossings), monthly marks, 2007-01→
2026-12 (239 months), same window as the live ledger.

| composite | total | CAGR | Sharpe | maxDD | Calmar |
|---|---|---|---|---|---|
| gated + cash0 (live ledger) | +358% | 7.97% | 0.55 | −44.1% | 0.18 |
| gated + cash@policy (free, no switch cost) | +446% | 8.92% | 0.60 | −39.7% | 0.22 |
| gated + cash@policy | +416% | 8.62% | 0.59 | −41.3% | 0.21 |
| gated + cash@3M T-bill | +420% | 8.66% | 0.59 | −41.7% | 0.21 |
| gated + SETHD index | +470% | 9.16% | 0.55 | −46.7% | 0.20 |
| gated + 1DIV TR (THB dividends) | +538% | 9.78% | 0.57 | −50.4% | 0.19 |
| **gated + gold (USD)** | **+1243%** | **13.97%** | **0.76** | **−30.1%** | **0.46** |
| **gated + gold (THB terms)** | **+1010%** | **12.89%** | **0.73** | **−26.6%** | **0.48** |
| gated + USD/THB carry | +333% | 7.66% | 0.52 | −49.3% | 0.16 |
| gated + MAI index | +105% | 3.68% | 0.27 | −69.5% | 0.05 |

Answer to "does it improve return per unit DD or add noise?": **gold
improves it decisively** — Calmar 0.18 → 0.46–0.48, maxDD −44% →
−27/−30%, CAGR roughly +5–6pp/yr. Cash-rate upgrades are worth
~+0.6pp/yr (real but small). SETHD/1DIV add return but *worsen* DD —
they're return sleeves, not defensives. USD carry and MAI are worse
than cash.

**Honest caveat — the edge is regime-concentrated.** Split the 102
flat months at 2019: gold's flat-month ann return is ~5.3% (Sharpe
0.37, maxDD −23%) in 2007–2018 vs ~18–24% (Sharpe 1.5–1.7) in
2019–2026 — the post-2019 gold bull does most of the work. Pre-2019
gold still beat policy cash on flat months (5.3% vs 2.6% ann) but
with equity-like vol; it is a *return substitute*, not capital
preservation. Treat the headline numbers as an upper bound conditioned
on the 2019–2026 gold regime persisting.

## Method

- Ledger: `~/set-eval/paper/ledger_sector_sector-mom12_mom12_regime6m.csv`
  — 239 monthly rows, 2007-01-31 → 2026-12-11, `invested=0` on 102
  rows (42.7%), 19 flat episodes, longest 17 months (2023-04 →
  2024-08).
- Baseline verification: rebuilding equity from `turnover` +
  `port_ret_mo` with 0 flat-leg return reproduces the ledger `eq`
  column to max abs diff 3.0e-05 (rounding only).
- Sleeve returns are close-to-close over each (rebalance, earn) month
  pair; missing marks → NaN. In composites a NaN sleeve month earns
  the BoT policy rate with the sleeve off (coverage-fair fallback).
- Cost: same `0.15% × |Δw|` convention as the book; a flat↔invested
  crossing with a risky sleeve costs ~0.30% each way (sell book +
  buy sleeve, then reverse) — ~0.6% of book per episode, already net
  in every composite number. The cash-only "free" row shows the
  switch-cost drag is ~30pp total over the window.
- Restricted window `--restrict-from 2011-09-30` (183 rows, 83 flat)
  gives the apples-to-apples cross-sleeve comparison since SETHD and
  1DIV only have marks from 2011-08.

## Sleeve stats inside FLAT months only

| sleeve | n | ann % | vol % | Sharpe | hit | maxDD % |
|---|---|---|---|---|---|---|
| cash0 (ledger) | 102 | 0.00 | 0.0 | — | 0.000 | 0.0 |
| cash @ BoT policy rate | 102 | 2.06 | 0.3 | 7.28 | 1.000 | 0.0 |
| cash @ 3M T-bill | 102 | 2.15 | 0.3 | 7.67 | 1.000 | 0.0 |
| SETHD index (px only) | 83 | 4.73 | 18.3 | 0.26 | 0.542 | −34.5 |
| 1DIV total return | 83 | 6.50 | 19.0 | 0.34 | 0.518 | −41.3 |
| **gold USD (XAUUSD)** | 102 | **14.74** | 16.5 | **0.89** | 0.598 | −22.6 |
| **gold THB (XAU×USDTHB)** | 102 | **12.33** | 15.7 | **0.79** | 0.569 | −20.8 |
| USD/THB carry | 102 | 0.30 | 7.9 | 0.04 | 0.529 | −12.6 |
| MAI index | 102 | −6.07 | 23.0 | −0.26 | 0.471 | −66.7 |

SETHD/1DIV cover only 83 of 102 flat months (series start 2011-08);
the other 19 earn policy cash in their composites.

## Restricted window (2011-09-30 →, all sleeves covered)

| composite | total | CAGR | Sharpe | maxDD | Calmar |
|---|---|---|---|---|---|
| cash0 | +103% | 4.78% | 0.40 | −44.1% | 0.11 |
| cash@policy | +119% | 5.30% | 0.44 | −41.3% | 0.13 |
| SETHD | +140% | 5.93% | 0.38 | −46.7% | 0.13 |
| 1DIV TR | +169% | 6.72% | 0.41 | −50.4% | 0.13 |
| **gold USD** | **+491%** | **12.40%** | **0.75** | **−26.8%** | **0.46** |
| **gold THB** | **+405%** | **11.25%** | **0.72** | **−26.6%** | **0.42** |
| USD carry | +94% | 4.44% | 0.38 | −49.3% | 0.09 |
| MAI | +20% | 1.22% | 0.17 | −69.5% | 0.02 |

Ranking is unchanged on the coverage-fair window: gold dominates,
cash-rate upgrade is a small positive, equity-like sleeves don't
defend.

## Regime concentration (the caveat that matters)

Flat-month sleeve stats split at 2019-01:

| sleeve | 2007–2018 (n=51) ann / Sharpe / maxDD | 2019–2026 (n=51) ann / Sharpe / maxDD |
|---|---|---|
| gold USD | 5.30% / 0.37 / −22.6% | 23.91% / 1.71 / −16.0% |
| gold THB | 5.38% / 0.37 / −20.8% | 18.40% / 1.48 / −12.2% |
| cash@policy | 2.55% / 8.70 / 0% | 1.61% / 7.79 / 0% |

In the first half gold beat cash by ~+2.7pp/yr while adding 16–19%
vol — modest. In the second half it beat cash by ~+20pp/yr. The
composite improvement is therefore mostly a bet that the 2019–2026
gold bull persists. Gold also has no yield and its flat-month maxDD
(−21 to −23%) means a flat stretch can still cost a fifth of the
book — this is return enhancement, not defense in the capital-
preservation sense.

## Recommendation

1. **Candidate overlay: gold during FLAT months** — `gold_thb` edges
   `gold_usd` on Calmar (0.48 vs 0.46) and maxDD (−26.6% vs −30.1%);
   `gold_usd` wins raw return (+1243% vs +1010%). For a THB book,
   THB-terms gold (XAUUSD × USDTHB) is the natural quote; USD-terms is
   nearly identical ex-FX. Implementation would be a gold ETF or
   XAUUSD exposure funded from the flat leg.
2. **Also worth taking: the cash-rate upgrade.** Replacing literal
   0% cash with BoT policy-rate accrual adds ~+0.6pp/yr
   (+416% vs +358%) for zero risk — cheap fix regardless of the gold
   decision. (Not yet wired into `--flat-sleeve`; needs the BOT tables
   committed to `data/`.)
3. **Reject:** SETHD, 1DIV, USD carry, MAI as flat-regime defensives.
   SETHD/1DIV raise return but deepen DD; carry and MAI lose to cash.
4. **Adoption path:** `--flat-sleeve` is implemented in
   `live/set_sector_paper.py` (choices: `none`, `gold_usd`,
   `gold_thb`, `sethd`, `mai`, `usd_carry`) — verified against this
   eval to <0.05% relative. Next step if Tony wants it live: run the
   paper ledger with `--flat-sleeve gold_thb` (separate output file,
   does not touch the existing ledger) to build forward OOS evidence,
   and decide sizing (100% of flat months is what was tested; a
   partial weight scales return and DD ~linearly).

## Data provenance

- Lab series (read-only from the live checkout's gitignored
  `data/`): `xau_usd_spliced.csv` (Perth 1991–2000 + GC=F seam),
  `usd_thb_extended.csv` (bad ticks pre-2003 — window starts 2007 so
  unused), `sethd.csv`, `mai.csv`, `fred_EFFR.csv`.
- Harvested 2026-12-18 from bot.or.th BOTWEBSTAT (reportID 1011 +
  archive 223): `inputs/bot_policy_rate.csv` (monthly policy rate
  2005→2026, 205 rows), `inputs/bot_tbill_monthly.csv` (1M/3M/6M/1Y
  T-bill yields). FRED has no Thai policy rate — this scrape is the
  only source.
- `inputs/etf_1div_daily_tr.csv`: 1DIV.BK daily close + dividend
  total-return index 2011-08→2026-12 (TR index 1→2.288, ~5.5%/yr).
- Gold-THB = XAUUSD close × USDTHB close, aligned on XAU dates,
  forward-filled FX.

## Reproduce

```bash
cd experiments/gold-thb-usd-causality
.venv/bin/python research/set_flat_regime_defensive.py \
  --data ~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/data \
  --ledger ~/set-eval/paper/ledger_sector_sector-mom12_mom12_regime6m.csv \
  --extdata ../../docs/reports/set-flat-regime-defensive-2026-12-18/inputs \
  --restrict-from 2011-09-30 \
  --out ../../docs/reports/set-flat-regime-defensive-2026-12-18

# live overlay check (writes separate ledger, does not clobber):
.venv/bin/python live/set_sector_paper.py \
  --data ~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/data \
  --from 2007-01-01 --regime6m --flat-sleeve gold_thb \
  --tag flat-goldthb --out /tmp/flatreg-check
```
