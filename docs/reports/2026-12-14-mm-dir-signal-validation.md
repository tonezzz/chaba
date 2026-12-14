# mm_dir signal validation — multiple-testing, stability, interaction, capacity

Card: `gold-cot-mm-dir-signal` (OPS-2432) · Date: 2026-12-14 · Follow-up to `2026-12-14-gold-flow-backtest.md`
Code: `experiments/gold-thb-usd-causality/validate_mm_dir.py` → `data/mm_dir_validation.json` (gitignored data; script is committed)
Data: `cot_gc.csv` → 2026-12-08, `xau_usd.csv` → 2026-12-11, `gld_flows.csv` → 2026-12-10. Sample 2011-06-01 → 2026-12-06, n=5,447 days.

**Headline under test:** when CFTC managed money *cuts* net gold longs (mm_dir = −1, sign of mm_net change over last 4 COT reports), next-5-session XAU return averages +0.167% vs +0.038% when adding — Welch t=2.33, **p=0.0198**, spread +0.129%/week.

## Verdict: REJECT

The p=0.020 does not survive honest accounting on any of the four axes. Details below.

## (a) Multiple-testing correction — fails decisively

Every hypothesis test actually emitted by `flow_eval.py` and `score_window.py` was enumerated (25 total):

- `flow_eval.py`: 3 quintile metrics × (Spearman ρ + Q5−Q1 Welch t) = 6 tests; mm_dir's directional table carried **no test in code** — the report's p=0.020 was a post-hoc Welch t on the two direction groups.
- `score_window.py`: 8 scored variants × 2 binomial tests (vs 50%, vs naive baseline) = 16 tests (threshold, always, cotgate, sentgate, sentaug, sentsolo, flowgate, flowz, flowfade → the walk found 16 p-values in `scored_window.json`).
- This validation adds 3 mm_dir variants (daily Welch, Mann–Whitney, per-report Welch) → **m = 25 tests**.

| test | raw p | Bonferroni p (×25) | BH q |
|---|---|---|---|
| mm_dir Welch (daily frame) | 0.0198 | **12.35 (≈1.0)** | **0.494** |
| mm_dir Mann–Whitney | 0.096 | ≈1.0 | 0.95 |
| mm_dir Welch (per-report) | 0.455 | ≈1.0 | 0.95 |
| best of the other 22 | ≥0.159 | ≈1.0 | ≥0.95 |

Bonferroni α = 0.002; BH at q=0.05 rejects nothing. The "one real signal" was the minimum p-value of a 25-test family — exactly what multiple-testing correction exists to catch.

**Effective-n caveat (the deeper problem):** the daily frame has n≈5,447 but mm_dir is constant within each ~4-day COT block and fwd5 windows overlap 5 days, so independent observations ≈ the ~1,065 COT reports. Re-run non-overlapping (one obs per report, fwd5 from avail-date close): spread shrinks to **+0.088%/week, p=0.455**. Most of the daily-frame significance is duplicated/overlapping data, not information.

## (b) Subperiod stability — one weak regime, not a stable effect

Daily-frame Welch cut-vs-add, fwd5 mean spread:

| period | n days | cut mean | add mean | spread | p |
|---|---|---|---|---|---|
| 2011–2016 | 1,851 | +0.045% | −0.153% | +0.198%/wk | 0.048 |
| 2017–2021 | 1,826 | +0.161% | +0.111% | +0.050%/wk | 0.53 |
| 2022–2026 | 1,770 | +0.305% | +0.161% | +0.144%/wk | 0.17 |

The entire effect is the 2011–2016 leg (driven by the 2011–2013 gold bear market, where "specs cutting" coincided with the secular downtrend ending). 2017–2021 is a coin flip; 2022–2026 has the right sign but p=0.17 on inflated n. Not a stable anomaly — a regime echo.

## (c) Interaction — not redundant with cotgate, but conditional at best

mm_dir correlates +0.30 (Spearman) with the mm_pctile *level*: specs are cutting net longs when positioning is already lower (mean pctile 0.37 cutting vs 0.55 adding). It is direction-of-change, not crowdedness — genuinely different information from the cotgate extreme gate.

2×2 on cotgate state (pctile >0.9 or <0.1 = suppressed) × mm_dir:

| | mm_dir=−1 (cut) | mm_dir=+1 (add) | cut−add |
|---|---|---|---|
| non-extreme (n≈3,739) | +0.188%/wk | +0.008%/wk | **+0.180%/wk, p=0.0078** |
| extreme (n≈1,708) | +0.122%/wk | +0.108%/wk | +0.014%/wk, p=0.88 |

Within pctile terciles the contrast survives only in the **low** tercile (+0.232%/wk, p=0.026); mid p=0.49, high p=0.13. Read: the signal, such as it is, lives in the "positioning low-but-still-falling" corner — precisely where a contrarian long already makes sense. Conditioning on cotgate extremes destroys it. Even the best cell (non-extreme, p=0.0078) does not survive the 25-test correction, and this conditioning was itself chosen post-hoc.

## (d) Capacity — no tradable edge over just holding gold

Daily mark-to-market sim, position set at close from info known that day, costs charged on turnover:

| rule | exposure | ann gross | ann vol | Sharpe gross | net @2bps | weekly turnover |
|---|---|---|---|---|---|---|
| long only when mm_dir=−1 | ~50% of days | +4.85% | 10.8% | 0.448 | +4.69% | 0.22 |
| spread (+1/−1/0) | ~100% | +4.22% | 15.7% | 0.268 | +3.90% | 0.43 |
| always long (baseline) | 100% | **+5.49%** | 15.7% | 0.349 | +5.48% | ~0 |

Costs are a non-issue (weekly COT cadence → ~0.2–0.4 turnover/week; even 5bps costs cost <0.5%/yr). The problem is the signal itself: the long-when-cutting rule **underperforms simply holding gold** on return (+4.85% vs +5.49%/yr) — its only edge is lower vol (half exposure). The long-short spread version is worse than baseline on both axes (Sharpe 0.27 vs 0.35). The "+0.13%/week spread" was a *between-group mean difference*, not a strategy return; gold's upward drift dominates both arms.

## Bottom line

- p=0.020 → Bonferroni p≈1.0, BH q=0.49 across the 25-test family. **Fails correction.**
- Non-overlapping per-report test: p=0.46 — the daily-frame n was inflated ~5×.
- Effect concentrated in 2011–2016; absent 2017–2021.
- Survives cotgate conditioning only in the non-extreme/low-pctile corner, itself a post-hoc slice.
- No capacity: the best rule is just a lower-volatility half-position in gold, beaten on return by buy-and-hold.

**mm_dir: reject as a signal.** Residual value is nil beyond what the cotgate pctile gate already captures. The honest prior from the parent report stands corrected: there is no standalone COT-direction alpha here — only the weak cotgate overlay verdict from `2026-12-14-gold-flow-backtest.md`.

## Reproduce

```
cd experiments/gold-thb-usd-causality
# data/: cot_gc.csv gld_flows.csv xau_usd.csv usd_thb.csv usd_eur.csv
#       scored_window.json (from score_window.py) — all gitignored, live on exec checkouts
.venv/bin/python validate_mm_dir.py   # writes data/mm_dir_validation.json
```
