# Breadth momentum nb10 — pre-registered test: NULL as a timing signal

**Date:** 2026-12-25 · **Card:** `lab-breadth-momentum-nb10`
(post-hoc motivation from `breadth-divergence-retest-2026-12-19.md`
T2 — the killed B2 compound states' 2×2 decomposition showed nb10
sign separating ~1.3–2.2pp of fwd-21d SET excess in every dist52
decile while the distance gate added ~nothing)
**Pre-registration:** `research/breadth_momentum_nb10.yml` —
committed **before** scoring (commit `f4eb310115c`); no spec changes
after results. All variants below (gap-21, contiguous, thinned ×
anchor + circular-shift) were pre-registered; nothing is post-hoc.
**Script:** `experiments/fdi-sector-impact/research/breadth_momentum_nb10.py`
**Machine output:** `experiments/fdi-sector-impact/data/breadth_momentum_nb10_summary.json`
(gitignored lab data)
**Run:** `python3 experiments/fdi-sector-impact/research/breadth_momentum_nb10.py`
(B=2000, seed=23, ~4 min)

## Data

`set_breadth_daily.csv` + SET index from `set_pit_stocks` via the
`$DATA_DIR` nightly mirror (breadth CSV refreshed 2026-12-24, through
2026-12-21; SET index through 2026-12-23). Calendar 12,656 SET days
(1975-04-30 → 2026-12-23), 6,396 breadth-valid (n_stocks≥100),
nb10 defined on 6,103. Sign split: **NEG (nb10<0) 3,577 days,
POS (nb10>0) 2,526 days, ZERO 0**. Note the asymmetry: NEG covers
more days in fewer, longer regimes (25 gap-21 episodes) vs POS
(52 episodes) — breadth deterioration is persistent, improvement
is choppiest near zero.

## Verdicts (headline)

| sign | T2 gap-21 episodes (pre-registered primary) | verdict |
|------|--------------------------------------------|---------|
| **NEG** nb10<0 → −fwd21d | n=25: **+1.33%/21d, WRONG SIGN**, anchor p=0.89, circ-shift p=0.80 | **KILL/NULL** |
| **POS** nb10>0 → +fwd21d | n=52: +0.13%/21d (median +1.27%), anchor p=0.0005, **circ-shift p=0.366** | **MONITOR → effectively NULL** |

**Overall: NULL.** The hypothesis does not survive the honest
test. Per pre-registered criteria: NEG is wrong-signed at onset;
POS's seductive anchor p collapses under the clustering-preserving
circular-shift placebo — the exact B2b failure mode, again.

## T1 — daily-state (autocorrelation-suspect, reported for continuity)

| state | n days | mean fwd-21d exc | t | era e1/e2 | circ-shift daily p |
|-------|--------|------------------|---|-----------|--------------------|
| NEG | 3,577 | **−0.67%** | −6.55 | −0.64/−0.70 | 0.218 |
| POS | 2,526 | **+0.85%** | +7.83 | +1.52/+0.18 | **0.0095** |

Sweep-convention iid anchor placebo degenerated for both (±21td
exclusion around thousands of clustered signal days left pools of
236/264 candidates — "placebo pool too small", p=NaN). The
daily-mask circular-shift is the honest daily null: NEG's −0.67%
is NOT distinguishable from regime persistence (p=0.22); POS's
+0.85% is (p=0.0095) — but see below for why the actionable
onset version still fails.

## T2 — episode-level (the honest test)

Clusterings × placebos, all pre-registered. Anchor = matched-spacing
(>21td pairwise) draws with ±21td span exclusion, B=2000;
circ-shift = circularly rolled mask, same clustering recomputed.

| variant | n | mean exc | anchor p | circ-shift p | era e1/e2 |
|---------|---|----------|----------|--------------|-----------|
| **NEG gap-21 (primary)** | 25 | **+1.33%** | 0.89 | 0.80 | +0.96/+1.72 |
| NEG contiguous ≥3d | 236 | −0.94% | 0.0005 | 0.170 | −0.78/−1.09 |
| NEG thinned ≥21d | 251 | −0.32% | NaN (pool 236<251) | 0.377 | −0.04/−0.60 |
| **POS gap-21 (primary)** | 52 | **+0.13%** (med +1.27%) | 0.0005 | **0.366** | +0.30/−0.05 |
| POS contiguous ≥3d | 212 | +1.12% | 0.0005 | **0.015** | +1.61/+0.62 |
| POS thinned ≥21d | 221 | +0.50% | 0.0005 | **0.045** | +1.29/−0.29 |

Reading:

- **NEG is dead on every axis and then some** — the daily −0.67%
  *flips sign* at regime onsets (+1.33%). nb10<0 marks the MIDDLE
  of a deterioration regime, not its start; by the time a gap-21
  episode clusters, the damage is done and forward returns are, if
  anything, positive (post-selloff drift). This is the cleanest
  demonstration yet that daily breadth-state means are regime
  artifacts.
- **POS gap-21 onsets carry nothing** (+0.13%, circ p=0.37, e2
  negative). The daily +0.85% and the mid-regime contiguous/thinned
  variants (+1.12%/+0.50%, circ p=0.015/0.045) say a weak effect
  exists *inside* POS regimes — but it is a level covariate, not an
  onset signal. "nb10 flipped positive" is not a tradeable event.
- **Anchor p-values remain untrustworthy at this sample size.**
  Long POS/NEG episode spans (±21td exclusion around multi-month
  regimes) leave era-clustered candidate pools (236–534 of ~6,000
  days); POS gap-21's placebo mean is −6.4%/21d — an artifact of
  which eras survived exclusion. Where anchor and circ-shift
  disagree, circ-shift wins (same conclusion as the B2 retest).

## T3 — magnitude / era-split

nb10 terciles over 6,084 defined-valid days (daily obs —
descriptive; the level relation is real but heavily autocorrelated):

| tercile | nb10 range | n | mean exc | e1/e2 |
|---------|-----------|---|----------|-------|
| T0 (most negative) | [−0.53, −0.08) | 2,028 | −0.77% | −0.92/−0.62 |
| T1 | [−0.08, +0.03) | 2,028 | −0.36% | +0.06/−0.78 |
| T2 (most positive) | [+0.03, +0.42] | 2,028 | **+1.01%** | +1.68/+0.34 |

Monotone gradient, same ordering in both era halves (T1≈T0 within
noise in e2). **Spearman ρ(nb10, fwd-21d exc) = 0.114,
circular-shift p = 0.015** (era ρ: e1 0.124 / e2 0.060 — same sign,
decaying). The continuous relation survives the clustering-
preserving null at modest strength — this is the residual fact the
2×2 decomposition was pointing at, now measured honestly: breadth
level co-moves with next-month index excess, ρ≈0.1.

## T4 — optional z-score variant (ran)

z_nb10 (rolling-252 z, min 126d): 5,906 defined days.
Spearman ρ = 0.097, circ-shift p = 0.0175; tercile means
−0.61% / −0.29% / +1.00% — same monotone shape as raw nb10.
Confirms T3; nothing additional.

## Interpretation & verdict

- **As a sign-state timing/onset signal: NULL → verdict-dead.**
  Both directions fail the pre-registered primary; NEG is
  wrong-signed. Do not trade nb10 sign flips.
- **As a continuous regime covariate: weak positive evidence**
  (ρ≈0.10–0.11, circ-shift p≈0.015–0.018, era-consistent sign,
  monotone terciles). This is descriptive-grade: overlapping
  21d windows, ~6k autocorrelated obs, ρ small. If anyone wants to
  use it, it needs its own pre-registered tradable construction
  (e.g., as a regime filter/tilt on an existing book — a different
  hypothesis than "nb10 sign predicts returns").
- The B2 post-mortem call was right: nb10 sign carries the 2×2
  signal, but what it carries is a *level* effect, not a *timing*
  effect — and level effects at ρ≈0.1 do not clear the bar for a
  standalone signal.

## Multiplicity & caveats

Primary family = 2 signs × gap-21 episode test; ~20 scored cells
across T1–T4; Bonferroni context 0.05/2 = 0.025 — moot, nothing
survives the decisive test anyway. Breadth universe caveat
unchanged: lab PIT ~291 names, not the full SET register.
Calendar extended 3 days vs the retest (12,656 vs 12,653) —
immaterial.

## Reproduce

```bash
cd <worktree>
ln -sfn "$DATA_DIR/gold-thb-usd-causality/data/set_pit_stocks" \
        experiments/gold-thb-usd-causality/data/set_pit_stocks
ln -sfn "$DATA_DIR/gold-thb-usd-causality/data/set_breadth_daily.csv" \
        experiments/gold-thb-usd-causality/data/set_breadth_daily.csv
python3 experiments/fdi-sector-impact/research/breadth_momentum_nb10.py
```
