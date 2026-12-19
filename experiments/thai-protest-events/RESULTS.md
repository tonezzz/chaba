# Results — first pass (2026-12-19, n=15 events)

Index = SET (`data/set.csv`); CAR = sum of daily log returns over window,
anchored first trading day ≥ event date. Placebo = 5,215 days ≥60d from
events; bootstrap 10k resamples of n=15 → `pct_le` = share of placebo
window-means ≤ observed event mean (low = significant negative).

## Headline table (event mean vs placebo)

| window | event mean | placebo mean | pct_le |
|---|---|---|---|
| pre10 | −1.10% | +0.23% | 10% |
| day0  | −0.08% | +0.02% | 35% |
| m1p1  | −0.58% | +0.07% | 11% |
| m5p1  | −1.56% | +0.16% | **3%** |
| m5p5  | −1.78% | +0.26% | **4%** |
| m5p20 | +1.04% | +0.68% | 59% |
| m5p60 | +1.37% | +1.72% | 45% |

## Hypothesis verdicts

- **H1 V-shape: SUPPORTED.** Markets bleed ~1.6–1.8% in the week around the
  anchor (m5p1/m5p5 significant), then recover — m5p20 ≈ placebo+0.4pp,
  m5p60 flat vs placebo. Note: bleed begins *before* the anchor (pre10
  −1.10%) — anticipation/positioning, not just reaction.
- **H2 severity scaling: REJECTED as stated.** Severity-3 events are
  coup/crackdown *resolutions*: day0 +0.47%, m5p20 **+3.99%**, m5p60
  **+7.86%** — strongly positive. The market doesn't fear the protest, it
  fears the uncertainty; resolution is bullish. Sev1/2 onsets are the
  negative cells (sev2 m5p20 +0.13%, m5p60 −1.51%).
- **H3 sector asymmetry: WEAK/SUGGESTIVE.** tour_trans worst on m5p1
  (−0.79% excess) vs fin +0.03%; direction right, n far too small (the
  only hard transport shock, THP-0004 airport seizure, showed day0 **+1.47%**
  and m5p60 ~0 — the market shrugged it off).
- **H4 priced-in: PARTIALLY.** day0 ≈ 0 (35th pct — fully ignored on the
  day), m5p5 bleed is real, m5p60 ≈ placebo (no permanent damage ✓).
- **H5 youth-era desensitization: REJECTED.** |day0| youth-era (0010-15)
  ≈ 0.71% vs earlier era ≈ 0.70% — identical.

## Caveats

- **THP-0003 confound:** 2008-08-26 Government House event's m5p60 = −53%
  is the Global Financial Crisis, not the protest. One event drives much
  of the sev2 negative tail; excluding it, sev2 m5p60 ≈ flat.
- Clustering: THP-0011/0012 (+2d) and THP-0005/0006 (episode onset/climax)
  overlap windows — effective independent n < 15.
- Index-level only; company-level CAR (geopolitical engine) is the
  follow-up if sector asymmetry matters.

## Tradeable read

Marginal at best: the significant cell is the *bleed* (short-vol window),
not a long edge. Post-anchor drift m5p20→m5p60 ≈ +0.3pp over placebo —
below noise. The robust pattern worth keeping: **protest onsets = mild
negative drift for ~1 week; coup/crackdown resolutions = positive drift
for ~3 months**. A "fade the onset / buy the resolution" rule is
descriptive-grade only at n=15 — would need the company-level pass and
more episodes (2024 MFP dissolution aftermath) to promote.
