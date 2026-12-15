# Causality screen — transfer entropy + wavelet coherence (2026-12-15)

Card `signal-geom-causality` (OPS-2577), program
edge-exhaust-signal-geometry. Question from the gold regime map
(OPS-2541): the goldTHB edge is a THB-weakness phenomenon — does THB
weakness *lead* goldTHB returns (tradeable predictor) or is it
coincident (edge = gold beta in disguise)? Classic check: does DXY
lead XAU? All nonparametric — no linearity assumption.

Reproduce:

```bash
experiments/gold-thb-usd-causality/.venv/bin/python \
  experiments/trading-strategy-eval/causality_screen.py \
  --data ~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/data \
  --out docs/reports/edge-exhaust \
  --ns-shift 999 --ns-lin 399
```

Companions: `causality-screen-2026-12-15.json` (full stats, TE +
corr grids per direction, wavelet summaries, verdicts) and
`causality-screen-2026-12-15-grid.csv` (720-cell TE/corr table).

## Method

- **Nodes** (daily close → log returns, pairwise inner-joined on
  dates): `xau` XAU/USD (2011→), `thb` USD/THB *extended* (1991→),
  `dxy` dollar index (2010→), `set` SET index (2000→), `mai` MAI
  (2002→), `goldthb` = xau×thb derived. goldthb log-returns =
  xau_ret + thb_ret exactly, so its pairs are flagged `mechanical` —
  component→composite TE partly reflects shared variance.
- **Transfer entropy** (IDTxl-style histogram, sklearn-free):
  `TE_{X→Y}(L,H) = I( yFwd_H[t] ; x[t−L] | y[t] )` — does the X
  return L days stale add information about Y's next-H-day return
  beyond Y's own last return. L∈{0,1,2,5,10,21,42,63},
  H∈{1,5,21} → 24 cells per directed pair, 30 directed pairs.
  Quantile-binned B=4; every cell is predictive (target always
  forward) so all cells are lead cells of varying staleness —
  subsets FRESH (L≤5), STALE (L≥10), LAG0 (L=0) get separate
  max-statistics. The same-day (contemporaneous) coupling is *not* a
  TE cell; it is measured as corr(x_t, y_t) + NW-t.
- **Significance**: two surrogate nulls per direction, max-statistic
  over each cell subset (family-wise within pair×direction):
  - *shift* — circular roll of the source series (preserves marginals
    + autocorrelation, kills all cross-dependence); NS=999;
  - *linear* — FIR(63) fit y~x + AR(5) residuals, fresh AR(5) sims →
    reproduces the observed **linear** cross-correlation function
    (verified: lag-0 corr 0.634→0.650, −0.354→−0.390) but no nonlinear
    coupling → `p_lin_fresh` answers "does nonlinearity add anything".
    NS=399.
  BH-FDR across the 30 directed pairs (q<0.05); same-day corr gets BH
  across the 15 pairs.
- **Cross-correlation baseline**: Pearson corr(x[t−L], yFwd_H[t]) with
  Newey-West t (lag=H) — the clustered_edge single-series analog
  (`daily_collapsed_edge` degenerates on one-obs/day panels, same as
  determinism_screen).
- **Wavelet coherence**: manual Morlet CWT (ω0=6, periods 2–256d) +
  separable boxcar smoothing (time window ≈ scale, scale window 5
  bins); AR(1) surrogate pairs (NS=48) → per-scale 95th-pct threshold
  inside the cone of influence. Phase of the smoothed cross-spectrum
  → implied lead in days (verified sign on synthetic: 10d-delayed pair
  recovers +10.7d; independent-pair false-positive rate ≈5%).

## Verdicts (per unordered pair)

| pair | verdict | same-day corr (NW-t) | surviving direction (best cell, TE bits, p/q) | wavelet sig% |
|---|---|---|---|---|
| xau–thb | **xau leads thb [nonlin]** | −0.122 (−6.9) | xau→thb [0,1] 0.025, p=.004 q=.030, p_lin=.025 | 8.5% |
| xau–dxy | coincident | **−0.354 (−16.0)** | — | 10.2% |
| xau–set | coincident | +0.084 (+2.6) | — | 5.4% |
| xau–mai | coincident | +0.059 (+2.2) | — | 5.5% |
| xau–goldthb † | coincident | +0.880 (+12.7) | xau→goldthb [0,21] p=.040 q=.120 (miss) | 47.0% |
| thb–dxy | **dxy leads thb [nonlin]** | +0.173 (+9.3) | dxy→thb [0,1] **0.034**, p=.003 q=.030, p_lin=.008 | 12.5% |
| thb–set | coincident | −0.089 (−6.6) | set→thb [0,1] p=.010 q=.060 (miss) | 8.7% |
| thb–mai | coincident | −0.032 (−2.0) | — | 6.7% |
| thb–goldthb † | **goldthb leads thb [nonlin]** | +0.330 (+8.6) | goldthb→thb [0,1] 0.023, p=.003 q=.030, p_lin=.003 | 7.2% |
| dxy–set | coincident (borderline) | −0.048 (−2.2) | dxy→set [0,1] p=.016 q=.080 (miss; seed-sensitive) | 6.5% |
| dxy–mai | **dxy leads mai [nonlin]** | −0.015 (−0.7) | dxy→mai [0,1] 0.015, p=.001 q=.030, p_lin=.013 | 6.3% |
| dxy–goldthb † | coincident | −0.254 (−11.4) | — | 5.8% |
| set–mai | coincident (bidirectional-marginal) | **+0.634 (+12.5)** | set→mai [1,1] p=.022 q=.094; mai→set [2,1] p=.028 q=.105 | **24.1%** |
| set–goldthb † | none | +0.044 (+1.4) | — | 3.9% |
| mai–goldthb † | none | +0.039 (+1.5) | — | 4.4% |

† mechanical pair (goldthb = xau+thb in logs).

## Headline answers

- **Does THB lead goldTHB? NO — hypothesis refuted.** thb→goldthb
  fresh-lead p=0.092 (q=0.184); best cell [1,21] TE=0.016 is a weak
  long-horizon hint only. The significant direction is the *reverse*
  composite: goldthb→thb p=.003 — but goldthb contains xau, and
  xau→thb is independently significant (below), so this is the XAU
  channel seen through the composite, not new information. Verdict:
  **coincident** — THB weakness does not lead goldTHB; the regime-map
  "THB-weakness edge" is same-day comovement (c0r=+0.33), consistent
  with "gold beta in THB terms" rather than a THB-leading predictor.
- **Does DXY lead XAU? NO.** dxy→xau p_fresh=0.74, xau→dxy 0.83 —
  nothing at any lag/horizon. Same-day corr −0.354 (NW-t −16) is the
  whole relationship: **coincident**. The classic daily DXY→XAU
  lead-lag is absent 2011→2026 on this data — gold and the dollar
  move together, neither leads.

## What DID survive: the global→Thai next-day channel

Four directions clear BH-FDR (q<0.05), all on the freshest cells
(L=0–1, H=1 — "today's close → tomorrow's return"), all flagged
`[nonlin]` (TE exceeds the linear-coupling surrogate):

| direction | best cell | TE (bits) | p_fresh | p_lin | reading |
|---|---|---|---|---|---|
| dxy→mai | [0,1] | 0.015 | .001 | .013 | DXY today → MAI tomorrow |
| dxy→thb | [0,1] | **0.034** | .003 | .008 | DXY today → USD/THB tomorrow (largest TE) |
| xau→thb | [0,1] | 0.025 | .004 | .025 | Gold today → USD/THB tomorrow |
| goldthb→thb † | [0,1] | 0.023 | .003 | .003 | composite of the xau→thb channel |

Borderline misses (q 0.06–0.11, flip with surrogate seed):
dxy→set (p=.016), set→thb (p=.010), set→mai / mai→set
(p=.022/.028, bidirectional — same-market lead-lag),
goldthb→mai (p=.036), xau→goldthb (p=.040), mai→xau (p=.044).

The pattern is coherent: **US-block/global assets (DXY, XAU) lead
Thai assets (USD/THB, MAI) by one day** — exactly the overnight-info
channel wave2 found for global equity indexes (post-SET-close global
moves land in next-day Thai prices). USD-strength → THB-weakness
next-day is the economically sensible sign (dxy→thb corr +0.13 at
[0,1]). Effect sizes are small (TE ≤ 0.034 bits) and partly nonlinear
(p_lin ≤ .025 for all four) — a real but weak lead-lag layer, not a
standalone signal; any use would be as a feature/regime input, matching
the program's honest prior.

## Does nonlinearity add anything?

**Yes, for the surviving leads.** All four FDR-passers have
p_lin_fresh ≤ .025 — their directed information is NOT reproduced by
a surrogate preserving the full linear cross-correlation function.
The linear baseline does fire at the same [0,1] cells (corr t up to
+6.1 for dxy→thb), so part of each lead is linear; TE's extra reach
is tail/nonlinear structure. For the bulk of coincident pairs
p_lin_fresh ≥ .05 — linear comovement fully explains them. Net: the
nonlinear screen earns its keep exactly at the margin where linear
corr is weakest.

## Wavelet coherence (corroboration only)

Absolute coherence saturates toward 1.0 under scale-proportional
smoothing — uninformative; the calibrated metrics are per-scale
AR(1)-surrogate exceedance and phase. set–mai has the most coherence
time (24.1% of valid cells, top ~97d, phase lead ~3d, R=0.89) —
consistent with its tight same-day coupling (c0r=0.63) plus the
marginal bidirectional TE. xau–goldthb's 47% is mechanical. No
wavelet phase pattern contradicts the TE verdicts; long-period
"leads" (±50–97d) are wrapped phase noise. Wavelet adds nothing
beyond confirming SET↔MAI coupling.

## Caveats

- TE uses 1-observation conditioning (ky=1), B=4 bins, H-day summed
  forward returns — a deliberately cheap screen; kNN/finer-embedding
  estimator variants could move borderline cells.
- p resolution 1/(NS+1) = 0.001 (shift) / 0.0025 (lin); surrogate
  draws are seed-dependent — borderline q≈0.06–0.12 cells (dxy→set,
  set↔mai) flip between runs.
- `thb` = usd_thb_extended (1991→); xau starts 2011 so xau pairs share
  n≈3.0–3.9k aligned days.
- goldthb pairs are mechanical (log returns add exactly) — read
  goldthb→thb as the xau→thb channel through a composite, not
  independent evidence.
- Wavelet smoothing is scale-proportional; only exceedance fraction
  and phase are meaningful.

## Verdict

**The two card hypotheses are refuted; a different, weaker lead
survives.** THB does not lead goldTHB (coincident — the regime-map
edge reads as gold beta in THB terms). DXY does not lead XAU
(coincident, c0r=−0.35). What survives BH-FDR is a **global→Thai
next-day channel**: DXY→THB (TE=0.034, the largest), XAU→THB,
DXY→MAI — all [0,1]-cell, all with a nonlinear component beyond
linear correlation. Consistent with the wave2 overnight-info
mechanism; too small (≤0.034 bits) to be a standalone signal —
candidate feature/regime input for the edge-exhaust program, not a
new book.
