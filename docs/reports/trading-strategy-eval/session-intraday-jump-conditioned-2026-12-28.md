# Session-intraday x jump-risk conditioning — does hi-jump degrade the edge?

2026-12-28 · card `set-session-intraday-jump-retest` (OPS-3536) ·
scripts `experiments/trading-strategy-eval/session_intraday_jump_conditioned.py`
+ `session_intraday_jump_robustness.py` · machine output
`session-intraday-jump-conditioned-2026-12-28.json`.

**Conditioned re-test of the `session-intraday` registry candidate
against the new per-name jump-hazard scores.** Question (Tony): on
hi-jump days (`score_h5 >= 0.75` or top decile) do intraday momentum
signals degrade? **Answer: no — and the one real gross effect (lunch-
gap fade) is, if anything, *stronger* on hi-jump names.** Everything
stays sub-cost at the 30bp RT bar in every regime; the jump score does
not identify days where the signals fail.

## Data

- `set_jump_risk_scores.csv` (phase-2 of
  `research/set_jump_hazard.py`, regenerated 2026-12-28 on tony-dell):
  **29 classified SET names**, daily 2003-05-02 → 2026-12-25.
  `score_h5` = trailing-252d percentile of the walk-forward OOS
  probability for `abs2_h5` (fwd-5d max |ret| > q98). Model pick is
  `UNI|h5|emp` (~90% of rows) or `UNI|h5|evt`.
- `set_intraday` bars (shared tier, refreshed through 2026-12-25):
  1h ~490d, 15m ~46d (from 2026-10-19), 5m ~28d (from 2026-11-16).
- **PIT join:** `score_h5[t]` uses features through close of day *t*
  (rolling windows include `ret[t]`), so it is only knowable for day
  *t+1* onward. All conditioning uses the **lag-1** score
  (`score_h5_lag`). A same-day join was tested as a leakage check —
  see Robustness.

Universe = the 29 scored names (all have 5m/15m/1h files). Symbol-days:
5m 761 · 15m 1,332 · 1h 14,137. Regime balance (lagged score_h5):
hi75+topdec ≈ 34%, lo50 ≈ 38%, mid ≈ 28%.

## Regimes

`score_h5_lag` is already a trailing percentile, so thresholds map
directly: **hi75** ≥0.75 (top quartile of own history), **topdec**
≥0.90, **lo50** <0.50, **vlo** ≤0.25. Primary contrast hi75+topdec vs
lo50; extremes topdec vs vlo as secondary.

## Results — paired per-date hi-minus-lo net-pnl difference

Per-date pairing (mean net pnl of hi-regime trades minus lo-regime
trades on the same date) controls for market-wide day effects.
`t` over dates; 30bp RT flat cost.

| variant | interval | n_trades | hi75 net bp | lo50 net bp | hit hi/lo | Δhi−lo bp (t) | topdec−vlo bp (t) |
|---|---|---|---|---|---|---|---|
| orb1h | 1h | 6,460 | −36.5 | −37.2 | .231/.236 | +1.3 (0.39) | −1.6 (−0.29) |
| fh1-cont | 1h | 10,783 | −32.4 | −29.5 | .357/.359 | −4.0 (−1.18) | −4.7 (−0.77) |
| fh1-rev | 1h | 10,783 | −27.5 | −30.5 | .397/.377 | +4.0 (1.18) | +4.7 (0.77) |
| gap-fade | 1h | 7,206 | **−10.1** | −17.8 | .436/.415 | +1.9 (0.57) | +6.3 (1.04) |
| gap-cont | 1h | 7,206 | −49.8 | −42.2 | .247/.262 | −1.9 (−0.57) | −6.3 (−1.04) |
| gapdn-long | 1h | 3,978 | **−6.4** | −20.7 | .434/.393 | +2.6 (0.59) | +5.4 (0.73) |
| close-trend | 1h | 9,597 | −27.8 | −32.1 | .256/.246 | +0.9 (0.63) | −3.7 (−1.54) |
| orb | 15m | 849 | −43.6 | −35.7 | .194/.262 | −6.3 (−0.72) | −0.8 (−0.05) |
| gap-fade | 15m | 812 | −18.2 | −23.7 | .333/.380 | +6.6 (0.95) | +15.3 (1.19) |
| gapdn-long | 15m | 448 | −15.1 | −27.4 | .300/.336 | +4.9 (0.51) | +26.6 (1.14) |
| orb | 5m | 527 | −41.1 | −45.8 | .217/.229 | +10.7 (1.17) | +38.1 (1.91) |
| gap-fade | 5m | 482 | −23.0 | −25.9 | .288/.366 | +7.1 (0.74) | +28.6 (1.47) |
| gapdn-long | 5m | 262 | −13.9 | −29.9 | .288/.286 | +11.9 (0.89) | +53.8 (1.21, 11 dates) |

(fh1-cont/rev, gap-cont, close-trend on 5m/15m and fh1-rev on 1h in
the JSON; sign-mirrored pairs share |t|.)

## Reading

- **No degradation anywhere on the spec'd conditioning.** Every
  hi-vs-lo paired t on 1h is |t| < 1.6; none approaches significance.
- **The lunch-gap family goes the *other* way**: hi-jump names show
  *higher* gross fade edge (gap-fade gross +19.8bp hi75 vs +12.2bp
  lo50 on 1h; gapdn-long +23.6 vs +9.3) and higher net/hit in every
  regime split. Mechanically sensible — jump-risk names gap more at
  lunch, and the fade harvests bigger dislocations. Still sub-cost:
  best cell is gapdn-long topdec at −5.4bp net.
- **Momentum proper (fh1-cont, orb, close-trend)** is ~zero-to-
  anti-predictive gross in ALL regimes — there is no edge to degrade.
  fh1-cont is the only variant with a mildly negative hi−lo delta
  (−4.0bp, t=−1.18) — noise.
- **Regime separation is real but modest**: lagged topdec score →
  mean |day ret| 135bp vs 114bp lo50 (1h); 163 vs 92bp on 5m (n=94).
  The score predicts *5-day-forward* extremes, so single-day |move|
  separation is diluted — expected.

## Robustness (session_intraday_jump_robustness.py)

Three alternative regime definitions, same panels:

- **A. Same-day `score_h5` (lookahead — sensitivity only):** flips
  sign on 1h — orb1h Δ=+12.9bp t=3.71, fh1-cont +8.9bp t=2.41. This is
  the leakage signature: score_t contains day-t's own return, so
  "hi-jump" mechanically coincides with days the momentum signal
  already won. Confirms lag-1 is required; a naive same-day join would
  have *falsely* reported hi-jump days as better for momentum.
- **B. Per-date cross-sectional decile of lagged score:** 1h all null;
  5m/15m gap-fade family shows +26–36bp diffs at t≈1.9–2.0 on 11–38
  dates — same direction as primary (hi-jump helps the fade), but
  far too few dates to call.
- **C. Lagged `score_emp_h5` (the dominant scorer anyway):** fh1-cont
  Δ=−8.8bp t=−2.43 (fh1-rev mirror +8.8) — first-hour momentum
  continuation is *worse* on emp-hi-jump days, i.e. fades better.
  gapdn-long +10.3bp t=2.12, gap-fade +7.1bp t=1.94 — again the fade
  family improves on hi-jump. With ~180 contrasts run across checks,
  isolated |t|≈2 results are within the multiple-comparison envelope;
  treated as suggestive, not findings.

## Verdict

**The jump-risk overlay does not degrade session-intraday signals —
it mildly amplifies the only real gross effect (lunch-gap fade /
gap-down-long) while every variant remains below the 30bp RT bar.**
Consistent with the OPS-3331/3523 finding that `score_h5` predicts
|move| *magnitude*, not direction: bigger jumps → bigger lunch gaps →
bigger fades, but not enough to clear costs. Recommendation: **no
change to session-intraday; keep jump score as a sizing/avoidance
flag for continuation-style entries** (radar-jump-risk-overlay's
usage). Shadow/advisory only — no live wiring, no registry variant
added (conditioning diagnostic, not a new scored slate).

## Caveats

- 5m (~28d) / 15m (~46d) depth → provisional; only 1h (~490d, 29
  names) carries statistical weight.
- 29-name universe = classified `set_pit_stocks` members (incl.
  delisted — anti-survivorship for scores; intraday bars exist for all
  29 through 12-25).
- `score_h5` is a per-name trailing percentile — "hi-jump" means
  unusual *for that name*, not an absolute jump probability; cross-
  sectional decile check (B) agrees.
- Cost model = flat 30bp RT; no bid/ask in bars (registry convention).

## Reproduce

```bash
python -m venv /tmp/jumpvenv && /tmp/jumpvenv/bin/pip install pandas numpy
/tmp/jumpvenv/bin/python experiments/trading-strategy-eval/session_intraday_jump_conditioned.py \
  --scores <set_jump_risk_scores.csv> \
  --data ~/CascadeProjects/chaba-data/gold-thb-usd-causality/data/set_intraday \
  --out docs/reports/trading-strategy-eval
/tmp/jumpvenv/bin/python experiments/trading-strategy-eval/session_intraday_jump_robustness.py
```
