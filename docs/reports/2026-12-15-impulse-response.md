# Impulse-response analysis — shock propagation across XAU/EUR/THB/SET

Card: `impulse-response-study` (OPS-2477)
Date: 2026-12-15 · Dispatch: dispatch-wt-20261215-110336-impulse-response-analysis-on-t (tony-macbook)
Research-only — no jobs, ledgers, alerts, or registry entries touched.
Machine-readable results: `docs/reports/2026-12-15-impulse-response.json`
Script: `experiments/gold-thb-usd-causality/research/impulse_response.py`

## Question

Tony's 2026-12-14 directive "explore impulse response": after a ±kσ daily
move in one panel variable, what does the forward path of every *other*
variable look like — revert, persist, or propagate? Two complementary
lenses: (A) empirical event-study IRF on impulse days, (B) VAR-based
orthogonalized IRFs. Connected to mean reversion: impulse decay rate ≈
local reversion speed; cross-validate against `god-mean-reversion`'s
OU half-life estimates.

## Data & method

Panel (inner-join on date, same convention as `analyze.py`):
`xau` (xau_usd.csv), `eur` (usd_eur.csv), `thb` (usd_thb.csv),
`set50`, `set100` index closes. **2,934 aligned obs,
2014-11-07 → 2026-12-11** (usd_eur start caps the sample, as expected).
Log returns = diff of log closes.

**Part A — empirical IRF.** Impulse at day *t* = |r_i,t| > 2σ where
σ = rolling 60d std of that variable's returns **lagged one day**
(min 40 obs) — no lookahead; responses measured from t+1. Same-variable
impulses kept ≥20 trading days apart (non-overlapping response windows).
69–78 events per variable. For every *other* variable: mean forward
cumulative log return at h ∈ {1,2,5,10,20}, split by impulse sign and
|z|-tercile → 600 cells. CIs: Newey-West(5) t-stats + circular
block-bootstrap over events (block=5 events, 1,000 reps) 90% percentile
CIs; BH-FDR q-values across all 600 cells.

**Part B — VAR IRF.** VAR(p) by OLS on the 5-var return panel;
AIC selects **p=2** (BIC picks p=1; ICs within noise — results identical
at p=1..4 for the reported metrics). Companion-form MA coefficients,
Cholesky-orthogonalized IRFs to h=60. Primary ordering global→local
`[xau, eur, thb, set50, set100]`; reversed ordering run as sensitivity.
CIs: moving-block bootstrap of the return panel (block=60d, 500 reps).
System stable (max companion eigenvalue 0.246).

**Mean-reversion link.** OU κ via OLS Δy on y_{t−1} per log level — the
*same estimator spec* as card `god-mean-reversion` — plus ADF(1)-t,
pair log-ratio spreads, AR(1) of returns, and IRF half-lives.

## Part A — event-study results

**Power caveat (read first):** the sign×tercile split leaves only
n = 8–16 events per cell (480/600 cells have n<15). Cell-level stats
are exploratory; the pooled pair verdicts below (n ≈ 70–78) and the
VAR are the reliable evidence. 62/600 cells reach q_BH<0.05, but only
**7 also have n≥15** — consistent with a mostly-null grid plus a few
real cells (listed at the end).

Pair verdicts (sign-aligned pooled responses; "aligned" = response ×
impulse sign, so symmetric propagation shows as same-sign):

| pair | verdict | aligned cum curve h=1/5/20 (%) | peak | end/peak | max NW \|t\| |
|---|---|---|---|---|---|
| xau→set50 | propagates* | +0.16 / +0.60 / +0.58 | +0.60%@h5 | 0.97 | 2.50 |
| xau→set100 | propagates* | +0.16 / +0.60 / +0.61 | +0.61%@h20 | 1.00 | 2.59 |
| set50→thb | propagates* | −0.05 / −0.11 / −0.36 | −0.36%@h20 | 1.00 | 1.99 |
| xau→eur | partial | −0.05 / −0.17 / −0.07 | −0.17%@h5 | 0.41 | 2.68 |
| eur→thb | partial | +0.49%@h20, sign-consistency 0.6 | — | 1.00 | 2.51 |
| set100→thb | partial | −0.18%@h2 → −0.08%@h20 | — | 0.42 | 2.23 |
| all other 14 pairs | none | \|max NW t\| ≤ 1.7 | — | — | ≤1.7 |

\* "propagates" here means the sign-aligned cumulative response retains
≥80% of its peak through h=20 — i.e. the co-move persists, it does not
mean a *tradeable lead*. Sign-context check: xau→SET is symmetric
(gold-up → SET +0.53%/20d, gold-down → SET −0.69%/20d raw); set50→thb
is symmetric (SET-up → THB −0.32%, SET-down → THB +0.39% — baht
appreciates when Thai equities rally, sensible); thb→SET is strongly
**asymmetric** (THB-up → SET +1.17%/20d after an initial −0.33% day-1
dip; THB-down → SET −0.48%) — the aligned +0.84% headline is an
artifact, correctly verdicted "none".

Surviving cells (q_BH<0.05 **and** n≥15 — the only cell-level results
worth quoting):

| cell | n | mean | NW t | q |
|---|---|---|---|---|
| set50→eur, down, tercile 3, h20 | 16 | +1.23% | +4.59 | 0.0001 |
| set50→xau, up, tercile 2, h5 | 15 | +1.14% | +4.15 | 0.0008 |
| set50→thb, down, tercile 3, h20 | 16 | +0.65% | +3.13 | 0.020 |
| set100→eur, up, tercile 1, h5 | 15 | +0.59% | +3.01 | 0.028 |
| set50→thb, up, tercile 2, h5 | 15 | −0.59% | −3.51 | 0.008 |
| set100→eur, up, tercile 1, h2 | 15 | +0.23% | +3.26 | 0.015 |
| xau→eur, down, tercile 3, h2 | 16 | +0.18% | +4.85 | 0.0001 |

Pattern: **Thai-equity shocks transmit to FX/gold over 5–20d**
(set50→eur/xau/thb dominate the survivor list) — the reverse direction
(macro→SET) is weak at cell level. Equity→macro lead is the interesting
asymmetry; with n≈15/cell it needs out-of-sample confirmation before
anyone trades it.

## Part B — VAR results

VAR(2) on 2,933 return obs. Own-shock IRFs: significant impact at h=0,
half-life ≈ **0.5–0.7 days**, slight *negative* response at h=1
(bid-ask-bounce-style overreaction correction), cumulative ≈ impact —
no persistence. Consistent with returns AR(1) φ ≈ −0.03…−0.04
(insignificant).

Cross-variable IRFs (primary ordering; bootstrap 90% CI in JSON):

| shock→response | peak | peak h | half-life | cum(0..60) | robust? |
|---|---|---|---|---|---|
| thb→set100 | −0.0021 | 0 | 0.85d | −0.0031 | **yes** — CI [−0.0028,−0.0017]∌0; reversed ordering −0.0012 (same sign, ~half size) |
| thb→set50 | −0.0022 | 0 | 0.82d | −0.0030 | yes — same structure as set100 |
| xau→set100 | +0.0006 | 1 | 1.71d | +0.0008 | weak — h1 CI barely ∌0; sign flips under reversal |
| xau→thb | −0.0017 | 0 | 0.50d | −0.0017 | **no** — flips sign under reversed ordering |
| thb→xau | −0.0005 | 1 | 2.41d | −0.0010 | **no** — −0.0045 under reversal (ordering-driven) |
| all others | \|peak\| ≤ 0.0015 | — | — | ≈0 | noise |

**Ordering caveat that matters:** set50 and set100 are ~99% correlated.
Under the primary ordering set50's orthogonal shock absorbs essentially
*all* index variance (set50→set100 peak +0.0100 ≈ set50 own-shock
+0.0102, while set100→set100 collapses to +0.0008); reversed ordering
swaps the attribution exactly. Treat SET50/SET100 as **one equity
factor** — their mutual IRFs are not identified separately by Cholesky.

**The one robust cross-result:** a USD/THB up-shock (baht depreciation
innovation) produces a **same-day** negative response in both SET
indices (~−0.2%, CI excludes 0, survives ordering reversal at half
magnitude, decays with ~1-day half-life). Economically sensible
(foreign-flow channel) but it is *contemporaneous* — daily closes cannot
resolve whether THB leads SET intraday, so it is a confirmed
co-movement, not a tradeable lead.

## Mean-reversion connection

| object | estimate | half-life | verdict |
|---|---|---|---|
| xau log level | κ≈0, t=0.001 | ~1.5M d (≈unit root) | no reversion |
| eur log level | κ=0.0063/d, t=2.95 | 110 d | weak; ADF1 t=−3.04 (marginal vs −3.41) |
| thb log level | κ=0.0030/d, t=2.02 | 233 d | weak; ADF1 t=−1.91 fails |
| set50 log level | κ=0.0047/d, t=2.12 | 149 d | weak; ADF1 t=−1.99 fails |
| set100 log level | κ=0.0041/d, t=1.99 | 168 d | weak; ADF1 t=−1.89 fails |
| eur−thb spread | κ=0.0076/d, t=3.74 | 91 d | strongest pair-level κ; still ~3 months |
| thb−set50/100 spreads | κ≈0.0037–0.0039/d, t≈2.2 | 177–188 d | weak |
| returns AR(1) | φ = −0.042…+0.010, all \|t\|<2 | — | no daily predictability |
| VAR/empirical IRF HL | 0.5–2.6 d (return space) | days | shocks die in 1–2 days |

Two different half-lives, honestly separated: **IRF half-life** (0.5–2.6d)
is the decay of the *return response* — how fast a shock stops
propagating; **OU half-life** (91–233d where κ>0) is the decay of *level
deviations* — how fast price reverts to trend. They are not the same
object and should not be equated. What the comparison *does* show: where
level-mean-reversion is statistically present at all (eur−thb spread,
κ_t=3.7), its half-life is ~3 months — two orders of magnitude slower
than the return-space impulse decay. There is no asset-pair where a
fast IRF decay and a fast OU κ coincide; the daily panel offers no
short-horizon reversion edge.

**Cross-validation vs `god-mean-reversion`:** that card is still
in-flight on con01 (attempt 3, started 2026-12-15 09:56) — no half-life
estimates published yet, and its object (SET-stock z-scores) differs
from these index/FX levels anyway. This report's OU table uses the
identical estimator (OLS Δy on y_{t−1}, κ=−slope, HL=ln2/κ) so its
numbers drop straight into the same comparison when they land. Macro
panel prior: index/FX *levels* are near-unit-root (ADF fails nearly
 everywhere) — consistent with that card's premise that raw prices are
the wrong venue and z-scores/spreads are the honest test.

## Verdicts per pair

| pair | empirical (A) | VAR (B) | verdict |
|---|---|---|---|
| thb→set50/set100 | none (asymmetric artifact) | **−0.2% same-day, CI∌0, ordering-robust** | **propagates — contemporaneous only** |
| xau→set50/set100 | +0.6%/20d aligned, both signs consistent, but max\|t\|≈2.5 and VAR-linear≈0 | ≈0, ordering-unstable | **suggestive tail comovement — watch, not confirmed** |
| set50→thb | −0.36%/20d aligned, symmetric | ≈0 | weak propagation, sub-cost |
| set50→eur/xau | +1.1–1.2% cells (n≈15) | ≈0 | exploratory — equity leads macro? needs OOS |
| xau→eur | partial, decays by h20 | ≈0 | reverts-ish, insignificant |
| everything else | none | ≈0 | no transmission |

## Tradeable-structure assessment

**No pair clears the bar — no registry/wiki entry filed.** Reasoning:

- The only robust cross-effect (THB→SET) is *contemporaneous* (h=0 in
  the Cholesky system): daily closes cannot establish a lead, and its
  size (~0.2–0.3%) is at/below realistic transaction costs.
- xau→SET tail comovement (+0.5–0.7%/20d after 2σ gold days, ~6.5
  events/yr) is the most interesting candidate: symmetric, economically
  coherent (risk-episode comovement), but the linear VAR shows ≈zero
  transmission, the pair-level t≈2.5 does not survive strict
  multiple-testing across 20 pairs, and per-trade edge (~0.3% net of
  ~30bp) over ~6.5 trades/yr is thin. Filed as a **watch item** in this
  report only; if `god-mean-reversion` or a regime filter later
  conditions the episodes, it deserves a re-test.
- set50→{eur,xau,thb} cell-level leads (n≈15) are exactly the kind of
  result the multiple-testing guardrail exists for — logged, not acted on.

## Reproduce

```bash
cd experiments/gold-thb-usd-causality
~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/.venv/bin/python \
  research/impulse_response.py \
  --data ~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/data \
  --out-json ../../docs/reports/2026-12-15-impulse-response.json
```

(`--data` points at the tony-macbook/tony-dell exec checkout read-only;
`set50.csv`/`set100.csv` are gitignored and exist only there. The
experiment `.venv` has pandas+numpy — the script implements VAR/OU
manually, no statsmodels needed. `--boot-a/--boot-b` control reps.)
