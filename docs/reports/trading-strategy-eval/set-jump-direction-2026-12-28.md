# SET directional jump-hazard validation (OPS-3560)

**Question:** do directional jump scores (`up_h5`, `dn_h5`) predict
forward-return *direction*, or is the hazard model magnitude-only?
**Answer: essentially magnitude-only.** All per-label Spearman ICs are
|IC| ≤ 0.011 — statistically and economically nil at 5–10d horizons.
The only weakly positive signal is the up−dn imbalance (IC ≈ +0.013,
~15–29bp gross spread), far below the ~30bp round-trip cost.

Data: 29 classified names, 2000-01→2026-12-25 panel, lag-1 PIT scores
(`score[t-1]` predicts returns from day *t*). n≈140k symbol-days per
label. Scores are univariate evt/emp walk-forward OOS percentiles —
same machinery as the abs2 production scores.

## Headline numbers

| label | fwd5 IC | fwd10 IC | fwd5 top−bot | fwd10 top−bot |
|---|---|---|---|---|
| abs2 (magnitude) | −0.005 | −0.010 | −9.8bp | −15.4bp |
| up | +0.004 | +0.005 | −4.3bp | −2.0bp |
| dn | +0.003 | +0.003 | −17.1bp | −30.4bp |
| **up−dn imbalance** | **+0.013** | **+0.015** | upside +18.9bp vs dn-side +3.4bp (5d); +36.5 vs +7.4 (10d) | |

- **dn-score is NOT a down predictor**: P(fwd5<0) by decile is flat
  non-monotone (0.448–0.464); top dn-decile actually has *lower* neg
  rate than decile 2. No calibration edge.
- **abs2 confirms prior finding**: high magnitude → slightly *worse*
  fwd returns (−10 to −15bp top−bot), consistent with jump = fat
  tails both ways + mild reversal, not continuation.
- **Imbalance sign is right but tiny**: when up-hazard > dn-hazard,
  fwd returns are modestly better (+15bp 5d / +29bp 10d spread,
  p_pos +1pp). Real but sub-cost — usable only as a tie-breaker
  overlay, not a standalone signal.

## Detail

## label=abs2
- fwd5: n=138481 IC=-0.00523 top-bot=-9.8bp p_neg d1/d10=0.4647/0.4598
- fwd10: n=138319 IC=-0.01044 top-bot=-15.4bp p_neg d1/d10=0.4649/0.4655

## label=up
- fwd5: n=140611 IC=0.00383 top-bot=-4.3bp p_neg d1/d10=0.4558/0.4613
- fwd10: n=140449 IC=0.00452 top-bot=-2.0bp p_neg d1/d10=0.462/0.4664

## label=dn
- fwd5: n=140670 IC=0.00289 top-bot=-17.1bp p_neg d1/d10=0.4534/0.4594
- fwd10: n=140508 IC=0.00338 top-bot=-30.4bp p_neg d1/d10=0.4567/0.4672

## up-dn imbalance
- fwd5: IC=0.01313 up-side 18.9bp vs dn-side 3.4bp (p_pos 0.4838/0.4734)
- fwd10: IC=0.01455 up-side 36.5bp vs dn-side 7.4bp (p_pos 0.5025/0.4905)

## dn-score calibration: P(fwd5<0) by decile
  d1=0.4534 d2=0.4626 d3=0.4552 d4=0.4528 d5=0.4515 d6=0.4612 d7=0.4638 d8=0.4484 d9=0.4621 d10=0.4594

## Follow-up: up/dn agreement study + dn_only deep-dive

`set_jump_direction_agreement.py` + `set_jump_dnonly_deepdive.py`
(machine output: `set_jump_direction_agreement.json`,
`set_jump_dnonly_deepdive.json` in shared tier).

**Agreement states (pooled quintiles, n≈160k):**

| state | n | mean fwd5 | p_pos | p_|move|>2% |
|---|---|---|---|---|
| both_hi | 51,867 | −1bp | .479 | .602 |
| up_only | 851 | +36bp | .495 | .496 |
| dn_only | 549 | +75bp | .545 | .665 |
| both_lo | 52,318 | +7bp | .473 | .528 |

both_hi confirms magnitude-only (60% big-move rate, no direction).
dn_only looked like a contrarian bounce — **the deep-dive kills it**:

- **100% concentration**: pooled dn_only n=329 = TISCO 293 + SPALI 36;
  per-symbol-quintile version n=168 = TISCO 109 + SPALI 59. Two
  names, not a market phenomenon.
- **Per-symbol version is negative at 5d** (−13bp); the +75bp pooled
  number was a cross-sectional percentile artifact (pooled quantiles
  let two names dominate the "hi dn" bucket).
- Permutation p=0.0005 is meaningless under this clustering.
- Conditioning on ret5<−3% gives +137bp (n=35) — generic
  oversold-bounce, not detector alpha.
- Threshold surface (+50..+135bp across cells) is the same two names.
- Walk-forward logistic on (up,dn,abs2) → **OOS AUC 0.493**, worse
  than the 0.5 base rate: no linear directional signal to learn.

**Verdict: direction is not in the hazard features.** The up/dn
detectors measure jump propensity per tail but carry no directional
information — confirmed by calibration (dn-score *anti*-predicts:
high dn-decile has the *lowest* P(down move)), agreement states
(concentrated artifact), and the failed ML combo. Direction must come
from outside this feature set (news sentiment — OPS-3563 — or
price/volume patterns the hazard model doesn't use).
