# Gold flow backtest — GLD tonnage + COT positioning vs forward returns

Card: `gold-flow-backtest` (OPS-2391) · Run: 2026-12-14 · Code: `experiments/gold-thb-usd-causality/score_window.py` (+ `flow_eval.py`)

## Data

| file | coverage | notes |
|---|---|---|
| `gld_flows.csv` | 2004-11-18 → 2026-12-10 | SPDR daily archive; `tonnes` = trust holdings. ~9–12 NaN holiday rows/yr (US market closed); one 5-day gap 2012-10-31 (Hurricane Sandy NYSE closure). |
| `cot_gc.csv` | 2006-06-13 → 2026-12-08 | CFTC disaggregated futures-only, weekly, no gaps/NaNs. |
| `xau_usd.csv` | 2011-06-01 → 2026-12-13 | post-OPS-2298 GC=F-sourced closes (includes Sunday Globex sessions). |
| `returns.csv` | 2014-11-10 → 2026-12-13 | inner-join of xau/usd_thb/usd_eur log returns (usd_eur starts 2014-11 → OOS universe starts there). |

Point-in-time discipline: GLD flow features usable **+1 day** after row date (SPDR archive assumed next-morning publication); COT usable **+4 days** after report_date (existing `cotgate` convention). Holiday NaN rows are dropped *before* differencing, so a post-holiday Δtonnes correctly spans the closure. Signals act on day-t close → scored vs day-t+1 return (T+1).

## Variant table — walk-forward OOS, last-30 window ending 2026-12-11

| variant | OOS preds | OOS acc | window acc | window (k/n) | Wilson 90% CI | read |
|---|---|---|---|---|---|---|
| threshold (baseline) | 1791 | 0.5209 | 0.3667 | 11/30 | [0.239, 0.517] | — |
| always | 2897 | 0.5085 | 0.4667 | 14/30 | [0.326, 0.613] | — |
| cotgate | 1256 | 0.5279 | 0.3667 | 11/30 | [0.239, 0.517] | suppress on mm_net pctile extreme |
| **flowgate** | 1256 | 0.5279 | 0.3667 | 11/30 | [0.239, 0.517] | **identical to cotgate** (same rule, card name) |
| **flowz** | 1096 | 0.5100 | 0.4000 | 12/30 | [0.267, 0.549] | keep signal only if it agrees with flow |
| **flowfade** | 1791 | 0.5187 | 0.3667 | 11/30 | [0.239, 0.517] | contrarian flip at blow-off extremes |

No variant meets the card metric (>60% directional accuracy); the whole complex is in a weak regime — naive always-up on the same last-30 days is only 0.433.

## Verdicts

- **flowgate (= cotgate): weak positive, keep as overlay.** Suppressed 535 signal-days where the threshold model's accuracy was 50.5% vs 52.8% on kept days → +0.7pp OOS accuracy on 30% fewer trades. Directionally sensible (crowded mm positioning = fragile trend) but well inside noise (CIs overlap completely). Not alpha; a modest risk filter.
- **flowz: reject.** The agreement filter removed 695 signal-days that were actually the model's *better* calls (53.8% acc suppressed vs 51.0% kept). Flow disagreement does not predict signal failure — if anything, flow-agreeing days were worse. ETF flow does not "confirm" the THB signal.
- **flowfade: no evidence (underpowered).** The joint condition (|Δtonnes₅ z|>2 AND mm_net pctile beyond 0.9/0.1 tails) fired only **16 times in ~11.5 years**. On those flips the fade went 6/16 vs the base call's 10/16 — slight negative, meaningless n. Clusters: 2016-03/06 tops, 2015-07/2022-07 bottoms — i.e., it does catch real blow-offs, just too rarely to matter.

## Standalone flow signal (unconditional, `flow_eval.py`, n=5448 days 2011-06→2026-12)

Target: next-5-session gold return. Full table in `data/flow_eval.json`.

| predictor | Spearman ρ (p) | Q5−Q1 spread | verdict |
|---|---|---|---|
| `tonnes_dt5` | −0.011 (0.43) | −0.136%/wk (p=0.16) | no lead; slight contrarian tilt |
| `tonnes_z5` | −0.016 (0.25) | −0.074%/wk (p=0.41) | nothing |
| `mm_pctile` | −0.002 (0.89) | +0.029%/wk (p=0.73) | nothing |
| `mm_dir` (specs adding vs cutting mm_net) | — | **+0.128%/wk when cutting (p=0.020)** | rejected on multiple-testing validation (see below) |

- **ETF tonnage flows do not predict next-week gold returns.** Quintile up-rates are 0.49–0.55 everywhere; both extreme tails (z5>+2 creations *and* z5<−2 redemptions) show *positive* mean fwd returns (+0.41%/+0.54% per week) — gold's upward drift dominates any flow effect. Extreme creations actually had the higher up-rate (0.588): flow chases price, confirming the honest prior.
- **mm_dir is the interesting find:** when managed money is *cutting* net longs, next-week gold return averages +0.167% vs +0.038% when adding (t=−2.33, p=0.020). Spec de-grossing precedes better gold returns — consistent with the contrarian/smart-money-divergence hypothesis. RESOLVED 2026-12-14 (gold-cot-mm-dir-signal): REJECTED — p=0.020 fails multiple-testing correction across the 25-test family (Bonferroni p≈1.0, BH q=0.49); non-overlapping per-report test p=0.46; effect concentrated in 2011–2016; no tradable rule beats buy-and-hold. See `2026-12-14-mm-dir-signal-validation.md`.
- `mm_pctile` level (crowdedness) has zero unconditional power — crowdedness only mattered as a *gate* on existing signals (flowgate), not as a signal itself.

## Honest priors — confirmed

ETF flows are coincident with price (creations chase rallies): confirmed — no lead at any horizon tested, extremes don't revert. The blow-off-fade hypothesis found no support unconditionally. Chinese/central-bank flows remain untestable here: WGC publishes quarterly aggregates, PBoC monthly with ~2-month lag — regime context only, not daily-backtestable. GLD tonnes measures **only SPDR** — not SGE/Chinese demand, not IAU/GLDM/Xetra, not futures positioning (that's the COT leg).

## Data-quality notes

- `gld_flows.csv`: ~206 NaN rows = US market holidays (~9–12/yr, consistent across all columns) — handled by dropping before differencing. `tonnes` flat-lines (Δ=0) on ~44% of days — these are **real zero-flow days**, not stale prints (verified: non-zero deltas cluster on active flow days; weekend rows absent except 3). One genuine gap: 2012-10-31 (+5d, Hurricane Sandy). Last row 2026-12-10 at fetch time — SPDR archive lags ~1–3 days behind price data.
- `cot_gc.csv`: clean — 1070 weekly rows, zero gaps >8d, zero NaNs.
- Lookahead guard: GLD features lagged +1d, COT +4d; rolling z-scores use only trailing data.

## Reproduce

```
cd experiments/gold-thb-usd-causality
python3 -m venv .venv && .venv/bin/pip install pandas numpy scipy statsmodels
# data/ needs the live CSVs from tony-dell exec checkout (gitignored):
#   gld_flows.csv cot_gc.csv xau_usd.csv usd_thb.csv usd_eur.csv
.venv/bin/python score_window.py   # writes data/predictions.csv + scored_window.json
.venv/bin/python flow_eval.py      # writes data/flow_eval.json + prints quintiles
```
