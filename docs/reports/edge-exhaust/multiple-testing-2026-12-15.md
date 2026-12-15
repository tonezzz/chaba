# Multiple-testing / deflated-Sharpe accounting — edge-exhaust census

Card: `edge-exhaust-registry-multiple-testing` (BEN-2540) · Date: 2026-12-15
Machine-readable artifact: `multiple-testing-2026-12-15.json` (same dir)
Code: `experiments/trading-strategy-eval/deflated_sharpe.py` (math) +
`multiple_testing_census.py` (census → JSON, reproducible)

## Headline

**No surviving candidate clears the deflated-Sharpe bar — at any
plausible trial count, including N as small as 5.** The best observed
annualized Sharpes (~0.55–0.75) are only ~2σ above zero over ~10 years;
once the expected maximum of N noise trials is used as the benchmark,
they all land far below the 5% significance line. This does not make
them worthless — the edge-exhaust program's forward paper books remain
the honest arbiter — but it means **no in-sample Sharpe in this repo
currently constitutes statistically significant alpha**, and the
registry must start counting trials before the next wave of variants
makes the bar even higher.

## 1. Trials census — every scored variant, by family

Counting convention: a **trial** = one distinct scored
parameterization (each cell of a parameter grid counts once).
Re-scoring the *same rules* on corrected data (PIT rescore, v3
missing-close rescore, corporate-action scrub, robustness passes) is
the same hypothesis re-measured — counted in `runs`, not `variants`.
Universe/window sensitivities of one rule likewise count once.

| family | variants | scored runs | contents |
|---|---|---|---|
| registry god strategies + wave-1 | ~50 | ~90 | 9 registry entries; respec-liqgate 7-variant gate grid ×2 universes; set-momentum PIT bake-off 17 runs (mom6/mom12/mom12m1/momvol/lowvol × SET50/SET100 + h30/50/100 filters + liq gate); sector-rotation coarse+fine × mom1/3/6/12; god-pit 7 buckets × raw/scrub; mean-reversion 5+2 |
| eval_mtf.py gold grid | 15 | ~30 | full VARIANTS list × close/next-open fills where run |
| gold paper books | ~6 | 8 | insample, insample-hyst, insample-vol + oos, oos-hyst, oos-mtf-verify, oos-sm2t15mh730, oos-vol |
| gold research evals | ~80 | ~120 | trended_grid 15 + trended_knn_grid 24 cells; flow/score_window/sentiment/walkforward/VAH/bias/mm-dir ~30; jump-hazard family ~20 (LR baseline + 8 classical + 4 LLM-judge + 3 DL + ensembles + THB/DXY legs) |
| signal screens | 702 | ~1,746 | daily grid 464 cells + SET intraday 128 + gold intraday 32 + candlestick screen 78 cells (42 PIT-daily + 36 1h top-30 liquid, edge-exhaust-candlestick-screen) = 702 unique (asset×signal×horizon) cells; regime-calendar 889 re-slices + screen_robust costs/ensemble/stability 171 re-measurements + candlestick v1/v2/consolidated re-scores counted as runs |
| VI quant backtests | ~45 | ~60 | vi-backtest v1/v2/v3-benchfix/midcap150 scorers; replay-ablation 16 variants; midcap replays ×3; US replay; EDGAR pilots ×2; flags/divstudy/mom-interact/sector-decay/div-decomp/us-validation ~15; phase0 run1/run2 |
| shadow books | 0 new | ~12 | VI 6 shadow variants + vi-us + set-eval OOS books — forward trackers of already-counted variants |
| misc research evals | ~185 | ~220 | session-intraday ~40 cells (self-reported "7 questions × ~4–8 variants"), Hurst gates ~18, news-sentiment ~70 cells + ~5 overlays, liquidity-disentangle 2, global-index waves ~20, industry/FDI/corporate linkage ~15, impulse-response ~10, misc ~10 |
| **total** | **~1,083** | **~2,286** | |

The census is an estimate at the family level where sources don't
publish exact counts (marked `~`); the durable per-variant record is
in `docs/reports/` scorecards, grid CSVs, and the registry itself.
**N ≈ 1,080 scored variants** is the honest headline; the exhaustive
count including every regime re-slice is ~2,300.

## 2. Method — deflated Sharpe (Bailey & López de Prado 2014)

Per-period units; annualized Sharpe converted via √freq.

```
V0      = 1/(T−1)                                # Var[SR̂] under SR=0
E[max]  = √V0 · [(1−γ)·Φ⁻¹(1−1/N) + γ·Φ⁻¹(1−1/(N·e))]   # γ=0.5772 Euler
DSR     = Φ( (SR* − E[max])·√(T−1) / √(1−γ3·SR*+(γ4−1)/4·SR*²) )
```

DSR ≥ 0.95 = significant at 5% one-sided after correcting for the best
of N trials. `required_sharpe()` solves PSR(SR)=0.95 numerically.
Return skew/kurtosis used where computable (MAI, gold); normal moments
assumed elsewhere — flagged per row. A Bonferroni/Šidák per-trial bar
(`p < 0.05/N`) is also emitted; it is slightly more lenient than DSR.

VI correlations get the same treatment on the Fisher-z scale:
`z = atanh(ρ)·√(n_eff−3)`, bar = E[max z over N trials] + z₀.₉₅.

## 3. Required Sharpe vs trial count (T ≈ 2,800 daily obs, normal moments)

| N trials | E[max SR] ann. | required SR ann. (DSR≥0.95) | Bonferroni bar |
|---|---|---|---|
| 5 | 0.36 | 0.87 | — |
| 50 | 0.68 | 1.18 | 0.93 |
| 150 | 0.80 | 1.30 | 1.02 |
| 500 | 0.92 | 1.41 | 1.12 |
| 1,000 | 0.98 | 1.47 | 1.17 |
| 2,000 | 1.03 | 1.53 | 1.22 |

(MAI's fat tails — skew −1.32, exkurt 21 — push its required bar to
~1.51 at N=1,000; the table shows the normal-moment generic bar.)

## 4. Survivor scoreboard

| candidate | SR ann. | T | moments | DSR @N=1,000 | clears? |
|---|---|---|---|---|---|
| MAI dual-mom | 0.626 | 2,804 d | skew −1.32, kurt 24.1 | 0.13 | **NO** — needs ~1.51 |
| sector-mom12 (+regime6m) | 0.55 | 239 m | normal assumed | 0.21 | **NO** — needs ~1.11 |
| sector global-overlay | 0.53 | 239 m | normal assumed | 0.19 | **NO** |
| stock-mom6 PIT SET50 | 0.22 | ~2,750 d | normal assumed | 0.01 | **NO** (dead anyway) |
| gold base insample | 0.688 | 2,977 d | skew −0.67, kurt 12.9 | 0.19 | **NO** — and < buy-hold 0.743 |
| gold sm2-mh730 (best active MTF) | 0.745 | 2,977 d | skew −0.57, kurt 15.1 | 0.25 | **NO** |

Gold Sharpes were **computed this dispatch** by replaying
`live/paper_trade.py` in-memory on the committed data
(`xau_usd.csv`/`usd_thb.csv`), window 2015-06-01→2026-10-31,
cost_rt=0.0012, daily equity = N0 + realized P&L + open MTM
(N0 = median entry notional). Caveats: `gc_f_daily_vol.csv` is absent
in this checkout so `insample-vol` can't be faithfully reproduced
(vol5 NaN → filters no-op there); `mtf-sellmax2`/`sm2-trail25` post
Sharpe 0.752 but are **degenerate** (1 roundtrip ≈ buy-and-hold gold,
not the strategy's edge). Gold's best *active* variant is
`sm2-mh730` at 0.745 — still below the buy-hold benchmark's 0.743 is
close, and the strategy's claimed edge is vs a different benchmark
construction; either way it fails DSR.

Full per-N gradient is in the JSON artifact — e.g. MAI DSR falls
0.43 (N=50) → 0.13 (N=1,000); sector-mom12 0.57 → 0.21.

**Sensitivity — how small would N have to be?** Even at N=5 (as if
only five variants had ever been tried): MAI DSR 0.81, sector-mom12
0.89, gold-base 0.88, gold-sm2mh730 0.91 — **all still below 0.95**.
The candidates' Sharpes are marginally significant vs zero
(MAI PSR≈0.98) but not vs *any* non-trivial selection benchmark.

### VI score backtest ρ (correlation analogue)

| candidate | ρ | n_eff scenario | z_obs | bar | clears? |
|---|---|---|---|---|---|
| VI TH fwd-12m | +0.183/date mean (pooled 0.166) | pooled n=1,377 | 6.88 | 3.88 | YES |
| | | raw dates×names n=1,064 | 6.05 | 3.88 | YES |
| | | conservative eff-n=380 (≈5 independent yrs × ~76 names) | 3.60 | 3.88 | **NO** |
| VI US fwd-12m | +0.041 | all scenarios | ≤1.63 | 3.88 | **NO** |

The TH VI ranking is the one result that survives correction *if* you
accept pooled name-date observations as independent — but the
backtest's own caveat stands: 14 quarterly dates with overlapping 12m
forward windows give ≈4–5 independent time samples, and under that
conservative n_eff the z-score falls below the bar. Consistent with
the observed 2025 decay (per-year mean ρ: +0.16/+0.22/+0.26/+0.06).

## 5. Interpretation

- The survivors were selected *because* they looked best in-sample;
  the DSR says the look was not surprising given ~1,000 tries. The
  correct reading is not "no edge exists" but "in-sample Sharpe ≤0.75
  over ~11y cannot distinguish edge from selection luck here" —
  forward OOS (the accumulating paper books) is the only evidence
  that can still convict or acquit.
- This validates the program's existing posture: PIT-universe rescore
  → cost realism → walk-forward → **DSR gate** → paper tournament.
  The DSR gate (step 4 in the program spec) now has a number: at the
  current census, a daily-frequency candidate needs ≈**Sharpe 1.47**
  insample to be promotable on statistics alone; monthly-frequency
  candidates over ~20y need ≈1.1–1.2.
- Corollary for screening: single-cell grid "wins" (e.g. a signal
  screen survivor, a jump-hazard lane) are even further from
  significance — the screens' own split-half gates are necessary but
  not sufficient.

## 6. Registry rule (recommended, now encoded)

Added `multiple_testing` block to `strategy-registry.json`:

1. **Register-before-score**: every new strategy *or variant* must
   exist as a registry entry (or a declared variant under one)
   *before* its first scored run. Holdout discipline already enforces
   the window side; this closes the selection side.
2. **Trials counter**: `trials.cumulative_scored_variants` = 1,083 at
   census; +1 per newly scored variant; re-scores of an
   already-counted variant (PIT rescore, scrub, robustness pass) do
   NOT increment.
3. **Promotion bar**: DSR ≥ 0.95 against `trials.cumulative` at the
   candidate's own T, via `deflated_sharpe.py`. Candidates that can't
   reach it insample must justify promotion on forward-OOS evidence
   instead (the paper-book path) — the bar applies to *statistical*
   promotion, not to keeping a cheap forward tracker alive.

## 7. Caveats

- Census counts are family-level estimates where sources don't
  publish exact cell counts (`~` markers); order-of-magnitude is
  solid, exact N is not — and the conclusion is insensitive to it
  (nothing clears even at N=5).
- Trials are correlated (same data, nested variants); effective
  independent N is lower than 1,083 — but even N=50 fails everyone.
- Sector/mom6 Sharpes assume normal moments (ledgers live on
  tony-dell); fat tails would only raise their bars.
- Gold equity-curve Sharpe is a reconstruction convention
  (N0 = median entry notional); level is convention-dependent,
  the DSR verdict is not sensitive to it (0.69–0.75 all fail).
- DSR assumes roughly independent trials and common T; both are
  approximations — stated, not hidden.
