# VI-Quant Phase 2 — walk-forward backtest verdict (2026-12-13)

**Verdict: GO for a TH-scoped paper-trade card. NO-GO for the US sleeve and for real money.**

The Layer-1 business score predicts forward returns in the Thai universe — top quintile beats the equal-weight universe by ~+7pp/yr at 12m with a positive per-date Spearman on 13/14 dates — but shows no edge in the US universe (ρ ≈ +0.04, hit-rate below 50%). Caveats: survivorship-biased universe, overlapping windows, and a visibly weaker 2025 cohort. Paper trading is exactly the right next step to test whether the edge survives live.

Machine-readable companion: `docs/reports/vi-backtest-2026-12-13.json` (full obs panel). Generator: `scripts/vi-backtest.py` (stdlib only; `--lag`, `--limit`, `--refresh` flags; cache in `data/vi-backtest/`).

## Method (point-in-time)

- Universe: same as `scripts/vi-score.py` — 80 liquid SET names (siamchart turnover) + all 89 `US_TICKERS` = 169 names; 168 fetched (THCOM.BK bars unavailable).
- Score dates: 18 quarter-ends 2022-06-30 → 2026-09-30.
- Fundamentals: Yahoo `fundamentals-timeseries` (annual + quarterly BS/CF/IS), usable only after a **150-day publication lag** relative to fiscal year-end — no look-ahead. Sensitivity at 120/210d is stable (see Robustness).
- Score: each metric percentile-ranked cross-sectionally within (score date × region); component = mean of its metric ranks; total = spec weights (prof 20, consistency 15, balance-sheet 20, moat 15, owner 10, valuation 20), renormalized over components with data; ≥4/6 components required. **This is rank-based, not vi-score.py's absolute saturating thresholds** — see "Score semantics" below.
- Forward returns: 3/6/12 months on `adjclose` (total return incl. dividends) from the Yahoo chart API.
- Benchmark: equal-weight universe mean (per region for splits).
- Obs: 2951 name-date scores → 2283 usable at 12m (14 dates), 2617 at 6m, 2784 at 3m.

## Headline results

| Horizon | n | dates | Spearman mean/date | pooled ρ | Q5−Q1 | hit% | univ mean |
|---|---|---|---|---|---|---|---|
| 3m | 2784 | 17 | +0.083 | +0.077 | +2.6pp | 49.7% | +3.3% |
| 6m | 2617 | 16 | +0.082 | +0.075 | +5.3pp | 50.8% | +6.8% |
| 12m | 2283 | 14 | +0.070 | +0.067 | +6.9pp | 49.5% | +12.2% |

Pooled stats mix THB and USD returns and hide the real story — **the edge is entirely regional**:

| Region | 3m ρ / spread | 6m ρ / spread | 12m ρ / spread | 12m hit% |
|---|---|---|---|---|
| TH | +0.126 / +1.7pp | +0.138 / +4.9pp | **+0.166 / +8.6pp** | **57.4%** |
| US | +0.048 / +3.4pp | +0.040 / +4.2pp | +0.044 / +5.0pp | 47.4% |

TH quintiles at 12m (mean fwd return): Q1 +1.9%, Q2 −3.2%, Q3 +1.6%, Q4 +6.5%, Q5 +10.5% — vs TH scored-universe mean +3.4%/yr → **Q5 excess ≈ +7pp/yr gross**.

### TH per-date consistency (12m Spearman)

| Entry year | mean ρ | positive dates |
|---|---|---|
| 2022 | +0.158 | 3/3 |
| 2023 | +0.218 | 4/4 |
| 2024 | +0.260 | 4/4 |
| 2025 | +0.060 | 2/3 |

Only one negative date (2025-06-30, −0.05). The signal is consistent through 2024 but **clearly decayed in 2025** — either regime dependence or crowding; the paper-trade card must track this explicitly.

### Not a size proxy

Spearman(score, log mktcap) = +0.21, but within-TH terciles of mktcap the 12m score↔return Spearman is +0.149 (small), +0.156 (mid), +0.204 (large) — the ranking predicts inside every size bucket.

## What actually drives the score (component attribution, 12m)

Mean per-date×region Spearman of each component vs fwd-12m:

| Component | ρ | Read |
|---|---|---|
| valuation | +0.141 | carries the signal (low P/E, P/B, high EY/FCF yield) |
| balance_sheet | +0.123 | low leverage / coverage helps |
| owner | +0.111 | dividend yield + consistency (insider% excluded — current-only) |
| profitability | −0.032 | ~zero |
| moat | −0.013 | ~zero |
| consistency | −0.085 | slightly negative |

Raw metrics (12m, within region): `pe` −0.162, `pb` −0.116 (low multiple → higher return = value effect), `earnings_yield` +0.129, `div_yield_ttm` +0.128, `rd_rev` +0.124, `net_debt_assets` −0.107, `intangibles_assets` −0.113, `nppe_assets` −0.099.

**Honest read:** the backtest validates the *combined screen*, but the predictive power sits in value + balance-sheet + dividends — the "VI quality" machinery (profitability, moat, consistency) contributes nothing measurable in this window, and consistency mildly hurts. Two interpretations: (a) quality is already priced into today's liquid Thai large-caps, or (b) the rank-based re-weighting diluted it. Either way, don't oversell the score as "business quality predicts returns" — it's closer to "cheap, solvent, dividend-paying Thai names outperform."

## US sleeve: no edge

ρ ≈ +0.04 at all horizons, hit-rate 47–48%, quintiles non-monotonic (Q5 excess ≈ 0). The only strong US cohort was 2022 (+0.24) — the AI/mega-cap melt-up; 2023–2025 are flat-to-negative. The US large-cap universe is too efficiently priced for a fundamentals rank screen at this frequency. **Exclude US names from the paper-trade scope.**

## Layer-2 entry trigger (secondary ask): inconclusive-negative

VI+ cross above VI− + close > 200d SMA + ADX ∈ [20,25], exit on opposite cross or 252d, on the 6 Phase-0 gated names:

| Sym | trades | strategy | B&H same span | exposure |
|---|---|---|---|---|
| BBL.BK | 7 | +5.3% | +92.8% | 7.0% |
| TOP.BK | 10 | −15.4% | +40.7% | 3.5% |
| RCL.BK | 9 | −2.6% | +17.4% | 9.1% |
| SPALI.BK | 5 | −2.5% | +25.3% | 3.2% |
| SIRI.BK | 8 | −3.7% | +198.5% | 7.4% |
| AEONTS.BK | 3 | +7.6% | +8.7% | 88.2% |

3–10 trades per name over ~4.5 years — far too few to conclude, but every name underperformed buy-and-hold and the trigger kept the book out of the market ~90% of the time. The ADX∈[20,25] band plus VI-cross is too restrictive to be useful as an entry filter in this form. **Do not carry this trigger into the paper-trade card**; revisit with a wider name set and event-study design if wanted.

## Robustness

- **Publication lag:** Q5−Q1 12m spread +7.3pp (120d), +6.9pp (150d), +4.8pp (210d); pooled ρ +0.067/+0.067/+0.059. Not an artifact of lag choice.
- **Overlapping windows:** quarterly score dates with 12m forwards share ~11 months of return — effective independent observations ≈ 3–4 years, not 14. Per-date t-stats are optimistic; the quintile spread + per-date Spearman distribution are the trustworthy stats.
- **Stale/halted names:** BANPU.BK bars end 2026-08-11 (amalgamation) — its post-halt "returns" are flat-lining artifacts, not real signal. THCOM.BK unfetchable. Both handled as missing data.

## Biases & caveats (full list)

- **Survivorship:** universe = today's liquid names; delisted losers are absent → returns inflated, edge overstated.
- **Restatements:** Yahoo timeseries serves as-currently-reported values; true PIT restatement history is unavailable.
- **Local currency:** THB and USD returns pooled in headline stats (region splits are clean).
- **No costs/slippage**; suspensions appear as stale-price gaps.
- **Owner component degraded vs Phase-0:** insider-ownership % is current-only → backtest owner score uses PIT dividend metrics only.
- **~5y fundamentals depth** caps early cohorts; names with <4 components are dropped.
- **Score semantics differ from vi-score.py:** Phase-0's absolute thresholds (score≥60 + MOS gate) are NOT what was backtested. What was validated is the *ranking*; a live paper-trade run should still use vi-score.py's gate for candidate selection and treat this backtest as evidence the ranking carries information.

## Phase-0 scorecard reconciliation (6 vs 20)

- **Authoritative:** `docs/reports/2026-12-12-vi-score-phase0.{md,json}` — generated by `scripts/vi-score.py` on master (commits 2d4d78e/1225bd8): 149 names (79 TH + 70 US), **6 gated** (BBL TOP RCL SPALI SIRI AEONTS — all TH). This is the scorecard to trust.
- **Run-2** (`...-phase0-run2.{md,json}`): produced by an experimental scorer inside dispatch/20261212-204436. Merge f2a16c5 explicitly kept master's `vi-score.py` and relocated only the report — **the run-2 scorer was never merged and its 20-candidate list is not reproducible from the repo**. It used a different universe (adds S&P500/N100 names like PYPL/INTU/CRM/ACN/QCOM/HON/ADP/NFLX/PG that are absent from master's `US_TICKERS`), different sub-score definitions, and a different IV heuristic (FCF/8% owner-earnings yield, gate price ≤ 0.77×IV). Treat run-2 as exploratory color, not a competing answer.
- Backtest universe note: master `US_TICKERS` now has 89 names (Phase-0 ran with `--us 70`); the backtest uses all 89.

## Recommendation — paper-trade card scope

- **Universe:** TH names only. Candidate selection: re-run `scripts/vi-score.py` live for the score≥60 + MOS gate, then rank gated + near-gated names by score; or equivalently take the top quintile of the TH score distribution at each refresh.
- **Expected gross edge:** ~+5–7pp/yr vs equal-weight liquid-SET universe at 12m, hit ~55–57%, before ~0.1–0.3% TH round-trip costs (affordable).
- **Refresh:** quarterly, aligned to score dates; minimum 4/6 components.
- **Kill criteria (write into the card):** two consecutive quarters where the portfolio trails the equal-weight TH universe, or the live score↔forward Spearman stays ≤0 for 2+ refreshes (2025 decay continuing = edge gone).
- **Explicit exclusions:** US names; the VI+/VI−/SMA/ADX Layer-2 trigger as an entry filter (inconclusive-negative above).
- **Position sizing:** equal-weight or score-weighted within the gated set; keep it paper — the biases above mean real-money sizing needs the paper evidence first.

## Reproduce

```
python3 scripts/vi-backtest.py                 # full run (~cached in data/vi-backtest/)
python3 scripts/vi-backtest.py --lag 120       # sensitivity
python3 scripts/vi-backtest.py --limit 20      # smoke subset
```
