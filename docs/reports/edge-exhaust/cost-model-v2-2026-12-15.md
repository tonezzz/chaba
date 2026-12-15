# Cost model v2 — per-name trading costs for the SET PIT universe — 2026-12-15

Card `trading-cost-model-v2-pername` (OPS-2585, edge-exhaust program).
Flat cost assumptions (0.15%/side SET, 0.4% RT VI) were the biggest known
measurement flaw: surviving strategies pick the *least* liquid names where
flat costs are most wrong. This builds a per-name, per-date cost estimate
from the PIT price/volume panel and re-scores the surviving books.

**Artifacts**
- `cost-model-v2-2026-12-15.json` — consolidated machine-readable results.
- `vi-th-pit-book-costv2-2026-12-15.{json,md}` — book sim rerun
  (`scripts/vi-th-pit-book.py --price-mode tr --cost-panel ...`).
- `sector-cost-v2-2026-12-15.json` + `ledger_sector_costv2_*.csv` —
  sector-mom12 name-level cost legs (`research/set_sector_cost_v2.py`).
- `vi-eval-costv2-2026-12-15.json` — dividend-owner eval rerun
  (`experiments/trading-strategy-eval/vi_eval_cost_v2.py`).
- Local-only panel (gitignored `data/cost-model-v2/`):
  `cost_panel.pkl` (date×sym cost bps/side), `metrics.pkl`
  (Amihud/vol/turnover per name), `per_name_costs.csv`,
  `cost_panel_long.csv.gz`, `calibration.json`.
- Scripts: `experiments/trading-strategy-eval/cost_model_v2.py`,
  `experiments/trading-strategy-eval/vi_eval_cost_v2.py`,
  `experiments/gold-thb-usd-causality/research/set_sector_cost_v2.py`;
  `scripts/vi-th-pit-book.py` gained `--cost-panel/--cost-scales`.

## 1. The model

`cost_bps(d,s) = a + b·illiq_z(d,s) + c·vol_z(d,s)` per side, clipped to
[6, 400] bps.

- **illiq** = Amihud illiquidity: 60-trading-day mean of
  `|ret_d| / (close_d·volume_d)` on each name's native siamchart rows
  (min 40 obs), log10-transformed before z-scoring.
- **vol** = 60d std of daily close-to-close returns.
- **z-scores** are cross-sectional per calendar date across all PIT names
  with valid metrics (metrics ffilleld ≤10 trading days so halted names
  drop out; need ≥20 names per date).
- **a** is fitted so the *liquid cohort* — SET50 members at date, or
  top-tercile trailing-252d median turnover for non-members — has median
  cost = **15.0 bps/side** (the spec target). b=15 bps/z, c=6 bps/z are
  judgement-set dispersion slopes: **no SET bid/ask spread data exists**
  in the repo (checked data dirs, intraday harvests, SSOT), so the slope
  is not regression-fit; the 1x/2x sensitivity bounds bracket the
  uncertainty. Participation/ADV caps are not binding: every book holds
  ≤~16 names EW, i.e. single-digit % of ADV even for the cheapest names.

### Achieved cost distribution (name-days, 2005→2026-12)

| cohort | n name-days | median bps | p10 | p90 | mean |
|---|---|---|---|---|---|
| liquid cohort (calibration target) | 391,797 | **15.00** | 6.0 | 23.5 | 15.1 |
| SET50 member | 255,282 | 11.54 | 6.0 | 20.9 | 12.5 |
| SET100-only member | 253,074 | 22.60 | 15.7 | 31.1 | 23.2 |
| non-member, top-turnover | 29,662 | 20.28 | 10.6 | 30.7 | 21.1 |
| non-member, rest | 573,128 | 37.07 | 25.4 | 58.6 | 40.3 |
| all names | 1,111,146 | 27.12 | 9.9 | 50.1 | 29.5 |

Per-date median is stable (p10 25.9 / median 27.1 / p90 28.6 bps) — the
cross-section, not the calendar, carries the signal.

Per-name medians (recent window, `per_name_costs.csv`, n=237 names):
median **25.8 bps**, p10 11.5, p90 51.0, max **101.5** (TWZ). The floor
binds only for mega caps (PTT, SCB, KBANK, BBL, KTB, CPALL, PTTEP, BDMS
≈ 6 bps). Most expensive: TWZ 101.5, KKC 96.0, TFI 89.2, EMC 85.6,
MILL 74.6, SAM 73.8, TYCN 69.3 — all sub-10M THB/day turnover names that
no surviving book holds (see §4).

## 2. Survivor re-scores

### 2a. sector-mom12-pit — BoP-gated, regime6m (2007-01→2026-12, 239 months)

Returns are bit-identical to the audited book by construction (same
G_bop panel, same `ssp.run` selection/regime/port_r math — the
`sector-flat` leg reproduces the audit's +362.7%/0.56 exactly). Only the
cost term changes: name-level implied weights `u_t = w_g/n_g` capture
membership churn *inside* continuing sectors that sector-level |Δw_g|
misses.

| leg | total | CAGR | Sharpe | maxDD | cost drag pp/yr | turnover (sec/name) |
|---|---|---|---|---|---|---|
| sector-flat (published) | +362.7% | 8.02% | 0.56 | −37.4% | 0.59 | 0.325 / 0.333 |
| name-flat15 | +361.4% | 8.00% | 0.56 | −37.4% | 0.60 | — |
| **name-v2 (1x)** | **+354.1%** | 7.91% | 0.56 | −37.4% | 0.68 | — |
| name-v2-x2 | +296.6% | 7.18% | 0.52 | −39.2% | 1.36 | — |

bench +114.2%, EW-all-PIT +60.7%. Name-level turnover is only ~2.5%
higher than sector-level (0.333 vs 0.325/mo) — intra-sector churn is
real but small; per-name rates average ≈ the flat 15bps because the
book holds large diversified sector baskets.

**Overlay variant** (same book + global-momentum veto, bovespa/msci_em/
ftse 21d composite — the audit's second BoP survivor; `ov-sector-flat`
reproduces the published +236.9%):

| leg | total | CAGR | Sharpe | maxDD | cost drag pp/yr |
|---|---|---|---|---|---|
| ov-sector-flat (published) | +236.9% | 6.30% | 0.57 | −26.1% | 0.72 |
| ov-name-flat15 | +236.5% | 6.30% | 0.57 | −26.1% | 0.73 |
| **ov-name-v2 (1x)** | **+230.8%** | 6.21% | 0.57 | −26.1% | 0.81 |
| ov-name-v2-x2 | +181.4% | 5.34% | 0.50 | −28.2% | 1.63 |

The overlay vetoes raise turnover (0.40/mo — re-entry churn after vetoes)
but the drawdown benefit (−26% vs −37%) survives every cost leg.
**Verdict: SURVIVES** — base keeps +297% and overlay +181% vs +114%
bench even at 2x cost.

### 2b. vi-th-pit-book — TR prices, quarterly 2022-06→2026-12

Canonical book rule (score≥60 & px≤0.77·IV, top-quintile fallback,
EW, COST_RT=0.004 flat) re-simulated with per-name costs on the same
selections (flat legs reproduce the TR baseline bit-for-bit, Δ=0).

| leg | total | bench | excess | cost drag pp/yr | vs flat total |
|---|---|---|---|---|---|
| pit:rank flat | +36.4% | −10.6% | +47.0pp | 0.73 | — |
| **pit:rank v2-x1** | **+37.3%** | −10.6% | **+47.9pp** | **0.54** | +0.9pp |
| pit:rank v2-x2 | +34.2% | −10.6% | +44.8pp | 1.08 | −2.2pp |
| pit:v1abs flat | −0.2% | −10.6% | +10.4pp | 0.45 | — |
| pit:v1abs v2-x1 | +0.1% | −10.6% | +10.7pp | 0.36 | +0.3pp |
| pit:v1abs v2-x2 | −1.7% | −10.6% | +8.9pp | 0.71 | −1.5pp |
| current80:rank flat | +56.6% | +29.5% | +27.1pp | 0.51 | — |
| current80:rank v2-x1 | +57.5% | +29.5% | +27.9pp | 0.33 | +0.9pp |
| current80:rank v2-x2 | +55.6% | +29.5% | +26.0pp | 0.65 | −1.0pp |

The flat COST_RT=0.004 (≈40bps/side on one-side turnover) was
**over-conservative** for this book: median cost of names it actually
selects is ~18.7bps/side (§4). At realistic costs the rank scorer's
excess *improves*; even at 2x it keeps +44.8pp excess over the window.
**Verdict: rank scorer SURVIVES** (cost was not its problem);
pit:v1abs stays marginal — positive excess but ~flat absolute return,
unchanged verdict at both cost scales.

### 2c. dividend-owner (vi-eval TH-80, quarterly top-quintile, 3m fwd)

Eval-harness book sim (`vi_eval_cost_v2.py`): same selections/returns as
`vi-evaluate.py`, cost = per-name rate on changed names / n_top.

| strategy | flat @0.15% | v2-x1 | v2-x2 (=flat @0.30%) |
|---|---|---|---|
| **dividend-owner** CAGR / excess | +21.7% / +16.1% | **+21.7% / +16.1%** | +21.2% / +15.6% |
| vi-v1-no-quality (bonus) | +18.8% / +13.3% | +18.8% / +13.3% | +18.7% / +13.1% |
| valuation-only (bonus) | +15.6% / +10.0% | +15.6% / +10.0% | +15.4% / +9.8% |

Per-period cost ≈10.8bps at 1x vs 10.7bps flat — the top-quintile
dividend names *are* the liquid cohort the model was calibrated on.
**Verdict: SURVIVES** — per-name costs change nothing material.

### 2d. gold variants — N/A for this model

The gold family (`experiments/gold-thb-usd-causality` paper-trade rule
and its regime-map variants) trades a gold bar + USD/THB leg at a
broker, not SET equities: the Amihud/turnover panel does not cover the
instruments and its cost is already *measured* (YLG round-trip
`cost_rt=0.0012`, inside this model's liquid-cohort range). Cost
sensitivity for those variants was already priced in the
`gold-regime-map-2026-12-15` variant grid (sellmax*/sm3-mh730 cut
round-trips 15→1–6). Their open question is edge-vs-buy-hold, not cost.
**Verdict: not applicable — already measured-cost instruments.**

## 3. Which holdings drive cost

- **vi-th-pit-book (pit:rank)** — cost_frac attribution top names:
  RCL, AP, QH, PSL, BCP, KKP, STA, ROJNA, STGT, AMATA (all 12–27bps/side
  medians; driven by *how often* they are traded, not by high rates).
  Most expensive names ever selected: ONEE 32.8, EPG 30.9, ORI 30.7,
  TQM 29.9, RBF 28.6, SINGER 28.3 bps — still ~half the flat 40bps.
  Median selection cost 18.7bps; no selection above ~33bps.
- **sector-mom12** — CENTEL tops attribution (18.7bps med, churns
  in/out of sector baskets), then DELTA (7.6bps but very high churn),
  HANA, KCE, IVL, MINT, BEC (34.5bps), MAJOR (25.8), STEC (27.0).
  Cost here is a *turnover/churn* story more than a rate story.
- **dividend-owner** — churn leaders KKP, TCAP, RATCH, SPALI, BANPU,
  TASCO, ICHI, EGCO — all liquid payers; cost/period ≈ flat by
  construction of the cohort.
- **Structural finding:** the flat-cost flaw was worst exactly where the
  program already killed strategies — `neglect-liquidity`/`god-pit`
  deliberately held the *lowest*-turnover names (model cost 40–100bps,
  i.e. 3–7x the flat assumption). The survivors all select liquid
  names, so flat 15bps was approximately right for them; the model's
  value is bounding the dead-family bias and stress-testing future
  screens that lean illiquid.

## 4. Sensitivity & verdicts

| survivor | 1x realistic | 2x stress | verdict |
|---|---|---|---|
| sector-mom12-pit base | +354% vs +114% bench | +297% vs +114% | **survives** |
| sector-mom12-pit +overlay | +231% vs +114% bench | +181% vs +114% | **survives** |
| vi-th-pit-book rank (pit) | +37.3% / +47.9pp xs | +34.2% / +44.8pp xs | **survives** |
| vi-th-pit-book v1abs (pit) | +0.1% / +10.7pp xs | −1.7% / +8.9pp xs | **marginal** (unchanged) |
| dividend-owner | +21.7% / +16.1pp xs | +21.2% / +15.6pp xs | **survives** |
| gold variants | n/a (broker-measured cost) | — | n/a |

## 5. Caveats

- b/c slopes are judgement-set (no SET spread tape exists); the 2x leg
  is the honest bound, not a confidence interval. If real effective
  spreads for mid-caps are ~2x the model, conclusions above still hold
  for every survivor.
- Amihud uses raw siamchart close×volume; TR adjustments move prices
  ~dividend yield, immaterial to the ratio's cross-section.
- CPAXT/DIF (current80-only names, no PIT file) and any name/date
  missing from the panel fall back to the per-date median (~27bps) —
  conservative vs their likely large-cap reality.
- Sector book: name-level cost applied to implied weights; returns
  identical by construction (validated: flat leg = audit bit-for-bit).
- vi-eval book: eval convention — no initial-buy cost, no weight drift;
  applied identically to flat and v2 legs.
- Cost panel covers the SET PIT pool (295 names); it does NOT cover
  MAI, US names, or the gold instruments.

## Reproduce

```bash
# cost panel (one-time, ~2 min)
python3 experiments/trading-strategy-eval/cost_model_v2.py
# vi-th-pit-book rerun (needs data/vi-backtest caches + PIT panel)
python3 scripts/vi-th-pit-book.py --price-mode tr \
    --cost-panel data/cost-model-v2/cost_panel.pkl \
    --out-prefix vi-th-pit-book-costv2 \
    --baseline docs/reports/edge-exhaust/vi-th-pit-book-tr-2026-12-15.json
# sector-mom12 name-level costs
python3 experiments/gold-thb-usd-causality/research/set_sector_cost_v2.py \
    --out docs/reports/edge-exhaust
# dividend-owner eval costs
python3 experiments/trading-strategy-eval/vi_eval_cost_v2.py \
    --strategies skill-dividend-owner,vi-v1-no-quality,valuation-only \
    --out docs/reports/edge-exhaust
```
