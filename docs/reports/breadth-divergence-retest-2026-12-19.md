# Breadth-divergence episode-level re-test — B2a/B2b survivors resolved

**Date:** 2026-12-19 · **Card:** `lab-breadth-divergence-retest`
(Tony-approved follow-up to `breadth-sweep-2026-12-19.md` B2 caveat)
**Pre-registration:** `research/breadth_divergence_retest.yml` —
committed **before** scoring (commit `168d5308820`); no spec changes
after results. Two clearly-labeled POST-HOC robustness additions
(circular-shift on the contiguous-run and thinned variants) were made
mid-run because the B2b verdict hinged on them — they are reported as
post-hoc, not pre-registered.
**Script:** `experiments/fdi-sector-impact/research/breadth_divergence_retest.py`
**Machine output:** `experiments/fdi-sector-impact/data/breadth_divergence_retest_summary.json`
(gitignored lab data)
**Run:** `.venv/bin/python experiments/fdi-sector-impact/research/breadth_divergence_retest.py`
(B=2000, seed=11, ~2 min for T1–T3; T4 gated out so no panel load)

## Data note

`set_breadth_daily.csv` was **regenerated on idc02** by
`live/derive_set_breadth.py` over the same 291 `set_pit_stocks`
panels (via the `$DATA_DIR` nightly mirror — the sweep's con01 copy is
not in the tier). Validation that it reproduces the sweep's file:
identical calendar (12,653 SET days, 6,395 breadth-valid), identical
signal-day counts (B2a n=1,115; B2b n=729), identical contiguous-run
episode counts (110 / 77). `set_pit_stocks_tr` symlinked for the
gated T4 (never reached).

## Verdicts (headline)

| signal | T1 episode-level (pre-registered primary) | verdict |
|--------|-------------------------------------------|---------|
| **B2a divergence-top** (near52w & nb10<0 → −fwd21d) | gap-21 episodes n=32: **+0.19%/21d, wrong sign**, p=0.64; circ-shift p=0.63 | **KILL** |
| **B2b catch-up mirror** (flat-depressed & nb10>0 → +fwd21d) | gap-21 episodes n=37: **−0.28%/21d, wrong sign**, p=0.34; circ-shift p=0.53 | **KILL** (as specified) |

**T4 regime-overlay: GATED OUT** — the pre-registered gate (B2a
T1 p<0.05 + era-consistent) failed, so the "does divergence-top
predict bad months for the 52w-high sim" question was never run.
No PROMOTE-TO-OVERLAY-STUDY for either signal.

The sweep's honesty caveat was correct: **both B2 survivors were
daily-state autocorrelation artifacts.** Under the clustering-
preserving circular-shift placebo — the honest null for clustered
signals — every variant of every test is NULL.

## T1 — episode-level re-test (the honest significance test)

Episode definition (pre-registered): signal days clustered by
gap >21 trading days; episode start = first signal day (starts are
then always >21td apart → non-overlapping forward windows).
Placebo: k episode-starts drawn pairwise >21td apart from the
breadth-valid pool, ±21td excluded around every episode span
(method=`separated`, B=2000). Circular-shift = secondary robustness
that preserves clustering exactly.

| variant | n | mean fwd-21d exc | anchor p | circ-shift p | era e1/e2 |
|---------|---|------------------|----------|--------------|-----------|
| **B2a gap-21 (primary)** | 32 | **+0.19%** | 0.64 | 0.63 | +0.20/+0.19 |
| B2a contiguous-run ≥3d (sens.) | 110 | −0.38% | 0.31 | 0.47 | −0.08/−0.68 |
| B2a thinned ≥21d (T3) | 102 | −0.09% | 0.63 | 0.60 | +0.32/−0.53 |
| **B2b gap-21 (primary)** | 37 | **−0.28%** | 0.34 | 0.53 | +0.04/−0.62 |
| B2b contiguous-run ≥3d (sens.) | 76 | +0.53% | **0.017** | **0.25** | +0.39/+0.68 |
| B2b thinned ≥21d (T3) | 84 | +0.58% | **0.0025** | **0.18** | +0.97/+0.17 |

Reading:

- **B2a is dead on every axis** — wrong sign at onset, NULL
  everywhere, both placebo families.
- **B2b's seductive anchor p-values (0.017 / 0.0025) do NOT survive
  the clustering-preserving placebo** (0.25 / 0.18). The contiguous
  and thinned samplings still draw multiple observations per
  regime episode; once the placebo reproduces that clustering, the
  effect is unremarkable. This is exactly the failure mode the sweep
  flagged — now confirmed with the proper null.
- Episode counts are small (32–110) because these are *regime
  onsets*, not events — worth stating plainly: the daily-state n's
  (1,115 / 729) were ~20–35× inflated.

## T2 — incremental value vs distance-from-52w-high

2×2 decomposition on breadth-valid, fully-defined days (daily-state
cell means, fwd-21d excess vs SET; the episode-level conditional
tests had degenerate placebo pools — 42 / 119 candidates — flagged
`pool_tiny`, reported but not scored):

| cell | B2a frame (gate=near52w, sign=nb10<0) | B2b frame (gate=flat-dep, sign=nb10>0) |
|------|----------------------------------------|------------------------------------------|
| A = gate & signal-breadth | n=1,115, **−0.74%** | n=723, **+0.93%** |
| B = gate & opp-breadth | n=1,204, **+0.59%** | n=1,333, **−0.84%** |
| C = ~gate & signal-breadth | n=2,446, **−0.64%** | n=1,797, **+0.82%** |
| D = remainder | n=7,867, +0.21% | n=8,779, −0.12% |

Distance-alone controls (episodes of the gate with breadth
unrestricted, vs full pool):

- **B2a near52w-alone: n=26 episodes, +2.53%/21d, p=0.999** — being
  near the 52w high is strongly *bullish*, the opposite of the
  divergence-top hypothesis. The negative B2a daily effect comes
  entirely from nb10<0, which is negative in **every** distance
  regime (−0.74% near high, −0.64% elsewhere).
- **B2b flat-depressed-alone: n=33, −0.04%, p=0.69** — the
  distance/flat gate contributes *nothing*; nb10>0 is positive in
  every regime (+0.93% flat-depressed, +0.82% elsewhere).

Decile table (dist52 deciles × nb10 sign, daily obs — descriptive):
the nb10<0-minus-nb10≥0 gap is negative in **all 10 deciles**
(range −0.3pp to −2.2pp), including the top decile where B2a lives
(−1.86pp). No decile shows the gap flipping sign — breadth sign is
a market-wide state variable, not a high-specific divergence.

**Answer to the card's question:** the compound B2 states are
*not* "redundant with distance-from-high" in the simple sense —
the distance gate is close to irrelevant and nb10 sign carries the
effect. But since T1 killed both signals, the practical verdict is:
**the divergence/catch-up constructs are dead; what survives as a
*hypothesis* is the simpler "10d net-breadth sign → next-21d index
return" (breadth momentum), which the 2×2 table motivates — carded
separately (`lab-breadth-momentum-nb10`) and it MUST pass the same
episode-level + circular-shift gauntlet before anyone believes it
(nb10 sign days cluster just as badly). The daily cell means above
are themselves autocorrelation-suspect and are not evidence by
themselves.

## T3 — non-overlapping days

Every-≥21st-signal-day thinning (forward windows cannot overlap):
B2a n=102 −0.09% p=0.63 (circ 0.60); B2b n=84 +0.58% anchor p=0.0025
but circ-shift p=0.18. Confirms T1 — thinned observations within one
long regime are still regime-correlated; only the clustering-
preserving placebo is honest, and it says NULL for both.

## Multiplicity & caveats

~8 scored cells (2 signals × T1/T2/T3 + gated T4); Bonferroni
0.05/8 = 0.00625 — moot since nothing survives anyway. Post-hoc
additions (contig/thin circular-shift) were run *because* B2b's
verdict hinged on them and are labeled; they could only have
*rescued* B2b, and they didn't. Breadth universe caveat unchanged:
lab PIT ~291 names, not the full SET register; effective sample
~2000→.

## Reproduce

```bash
cd <worktree>
ln -sfn "$DATA_DIR/gold-thb-usd-causality/data/set_pit_stocks" \
        experiments/gold-thb-usd-causality/data/set_pit_stocks
ln -sfn "$DATA_DIR/gold-thb-usd-causality/data/set_pit_stocks_tr" \
        experiments/gold-thb-usd-causality/data/set_pit_stocks_tr
.venv/bin/python experiments/gold-thb-usd-causality/live/derive_set_breadth.py
.venv/bin/python experiments/fdi-sector-impact/research/breadth_divergence_retest.py
```
