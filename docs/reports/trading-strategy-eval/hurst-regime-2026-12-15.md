# Rolling Hurst Exponent — regime detector evaluation

Card `hurst-regime-detector` (OPS-2476), evaluated 2026-12-15.
Machine-readable results: `hurst-regime-w126-2026-12-15.json` and
`hurst-regime-w252-2026-12-15.json` (same directory).

## What was built

- `experiments/trading-strategy-eval/hurst.py` — rolling Hurst exponent
  on log returns, two estimators per date:
  - **R/S**: rescaled-range analysis over ~7 geometric lags in
    [W/16, W/2].
  - **DFA**: detrended fluctuation analysis on the integrated return
    profile, same lag grid.
  - Regime labels at the card's 0.45/0.55 thresholds
    (`mean_reverting` / `random` / `trending`). The headline `regime`
    column is DFA-based (see calibration note); `regime_rs`,
    `regime_dfa`, `h`, `h_rs`, `h_dfa` are all emitted.
- `experiments/trading-strategy-eval/hurst_eval.py` — descriptive stats,
  ex-post gate reconstruction, latency/persistence metrics.
- Per-date H series CSVs: `experiments/trading-strategy-eval/data/hurst/
  hurst_<asset>_w<126|252>.csv` (gitignored data dir; regenerate with
  the commands below). Assets: `xau_usd, usd_thb, set, set50, set100,
  mai` from `experiments/gold-thb-usd-causality/data/` (index CSVs are
  gitignored — copied from the tony-dell lab checkout).

```bash
uv run --no-project --with pandas --with numpy \
  python experiments/trading-strategy-eval/hurst.py \
  --data experiments/gold-thb-usd-causality/data \
  --assets xau_usd usd_thb set set50 set100 mai \
  --window 126 --out experiments/trading-strategy-eval/data/hurst
# repeat --window 252, then:
uv run --no-project --with pandas --with numpy \
  python experiments/trading-strategy-eval/hurst_eval.py --window 126
uv run --no-project --with pandas --with numpy \
  python experiments/trading-strategy-eval/hurst_eval.py --window 252
```

The sector-mom12 gate test needs the ungated monthly ledger, rebuilt
from PIT stock data (57 MB, gitignored):

```bash
cd experiments/gold-thb-usd-causality
uv run --no-project --with pandas --with numpy \
  python live/set_sector_paper.py --from 2007-01-01 \
    --tag sector-mom12-ungated \
    --out ../trading-strategy-eval/data/paper-ungated
```

## Estimator calibration (important)

On iid Gaussian noise the two estimators do NOT agree at these window
sizes (40–80 reps each):

| window | R/S mean | DFA mean |
|--------|----------|----------|
| 126    | ~0.61    | ~0.48    |
| 252    | ~0.58    | ~0.49    |

R/S-on-returns is upward-biased ~+0.08–0.12 at W≤252 (finite-sample
effect; restricting to larger lags only trades bias for variance).
DFA is calibrated. Consequence on real data: `regime_rs` labels ~93% of
MAI days "trending" and R/S-vs-DFA regime agreement is only 26–56% —
R/S cannot serve as an independent second opinion at this window.
**Use DFA for any future H feature; treat R/S output as biased-high.**

## Descriptive findings — is H stable or noisy?

DFA-H (`h_dfa`) distributions and regime-label stability:

| asset | W | h_dfa mean | %time MR/random/trend | mean spell | median spell | trans/yr | label same as 21d ago |
|-------|---|-----------|-----------------------|-----------|--------------|----------|-----------------------|
| xau_usd | 126 | 0.468 | 42/36/22 | 4.8d | 2d | 74 | 57% |
| usd_thb | 126 | 0.522 | 21/42/37 | 5.9d | 3d | 45 | 51% |
| set     | 126 | 0.515 | 25/40/35 | 5.6d | 3d | 43 | 50% |
| set50   | 126 | 0.496 | 32/41/27 | 5.6d | 3d | 41 | 50% |
| set100  | 126 | 0.495 | 32/41/27 | 5.6d | 3d | 43 | 50% |
| mai     | 126 d | 0.564 | 17/29/54 | 6.2d | 2d | 39 | 56% |
| xau_usd | 252 | 0.455 | 45/39/16 | 11.1d | 4d | 32 | 63% |
| set     | 252 | 0.501 | 25/50/25 | 9.7d | 6d | 25 | 52% |
| mai     | 252 | 0.568 | 11/35/54 | 12.5d | 6d | 19 | 58% |

(Full table in the JSON; set50/set100/usd_thb W=252 omitted for
brevity — same pattern.)

**H is a noisy descriptor, not a stable regime.** Median regime spells
are 2–6 trading days with 20–70 transitions/year; a label is only
~50–63% likely to match its value 21 days later (3-class baseline
~33–40%). The series does carry real cross-asset information — gold
spends ~42–45% of time mean-reverting vs MAI's ~11–17%, and MAI is
the most trending asset (h_dfa ~0.56–0.57) — but day-to-day label
flips make it unusable as a precise timing signal.

## Gate test results

### sector-mom12 (monthly, SET index H)

Ex-post reconstruction validated against the live gated ledger:
regime6m replay matches `eq` to 5e-6. Costs: 0.15% x group turnover;
flat<->invested transitions cost 1.0 turnover unit.

| gate (W=126) | total | CAGR | Sharpe | maxDD | exposure |
|---|---|---|---|---|---|
| ungated | +330.0% | 7.63% | 0.44 | -58.9% | 100% |
| **regime6m (existing)** | **+358.3%** | **7.98%** | **0.55** | **-44.1%** | 57% |
| h>0.55 | +27.6% | 1.24% | 0.16 | -33.1% | 31% |
| h>=0.45 | +161.9% | 4.97% | 0.35 | -52.9% | 72% |
| h>0.50 | +109.8% | 3.81% | 0.32 | -36.7% | 52% |
| regime6m AND h>0.50 | +58.0% | 2.33% | 0.26 | -37.5% | 28% |
| regime6m OR h>0.55 | +426.1% | 8.73% | 0.55 | -38.3% | 74% |

At W=252 every pure-H gate is again worse than regime6m, and the
OR-combo flips sign (+346.6%/0.52/-46.8% — worse than regime6m).
The w126 OR-combo "improvement" does not survive the window change →
**not robust; rejected.**

### MAI dual-momentum (daily)

Rebuild validated against the scorecard ledger (max rel err 9e-5;
base reproduces +75.1%/4.98%/0.63/-20.9% exactly).

| gate overlay on base pos (W=126) | total | CAGR | Sharpe | maxDD |
|---|---|---|---|---|
| none (base) | +75.1% | 4.98% | 0.63 | -20.9% |
| h_mai>0.55 | -21.4% | -2.07% | -0.36 | -28.0% |
| h_mai>=0.45 | +6.6% | 0.56% | 0.11 | -21.1% |
| h_mai>0.50 | -15.3% | -1.43% | -0.18 | -21.2% |
| pure h_mai>0.55 (no mom rules) | -81.6% | -13.7% | -1.27 | -83.0% |

| gate overlay (W=252) | total | CAGR | Sharpe | maxDD | expo |
|---|---|---|---|---|---|
| none (base) | +75.1% | 4.98% | 0.63 | -20.9% | 24.3% |
| **h_mai>=0.45** | **+102.8%** | **6.32%** | **0.91** | **-13.2%** | 17.3% |
| h_mai>0.50 | +64.5% | 4.41% | 0.73 | -13.8% | 13.3% |
| h_mai>0.55 | +45.6% | 3.31% | 0.69 | -10.9% | 9.3% |
| h_fx>0.55 | +41.3% | 3.05% | 0.63 | -9.1% | 9.9% |

The W=252 `h_dfa>=0.45` veto ("don't be long MAI in mean-reverting
regimes") improves every metric and beats base in BOTH half-splits
(H1 Sharpe 0.75 vs 0.52; H2 1.07 vs 0.72) and all three thirds. **But
the identical gate at W=126 loses to base everywhere** — the effect is
window-fragile, it is 1 of ~18 gate x window cells tested on this
window (in-sample selection), and MAI index is not directly tradable.
Recorded as a candidate, not adopted.

### Head-to-head vs the existing momentum gate

sector-mom12's regime6m (SET 6m momentum > 0) beats every pure H gate
at both windows on Sharpe. On MAI the existing mom6m>0 + SMA200-exit
rules already encode the trend filter; layering H on top only helps in
the single W=252 cell above.

### Mean-reversion card

`god-mean-reversion` was still in-flight (con01) at eval time — no
landed candidates to gate-test. Handoff note for that card: use
**DFA, not R/S** (R/S noise floor ~0.58-0.61 at W<=252 makes its
0.45/0.55 thresholds meaningless); mean-reverting regimes are common
(xau ~42-45% of days, set100 ~32-34%), so an H<0.45 gate has real
coverage to work with; expect median label spells of ~5-12 days.

## Latency check — how stale can the label be?

Two measures:

1. **Label persistence** (above): the regime label itself flips on
   ~5-12 day spells; same-as-21d-ago agreement is only ~50-63%. A
   regime label is describing a slow-moving persistence average, not
   a state variable — it cannot mark turning points.
2. **Extra-lag decay on the one positive cell** (MAI, h>=0.45@w252):
   applying the gate with the H label lagged an extra 0/5/10/21/42/63
   days gives +102.8/+66.4/+83.8/+99.7/+71.9/+121.3% — performance does
   NOT degrade with staleness (if anything improves at 63d), i.e.
   whatever the W=252 gate captures is a slow tilt, not a timing
   signal. For the rejected gates (W=126 MAI, all sector gates) lag
   decay is moot — they underperform at lag 0 already.

## Verdict

**useful-descriptor-only — do not adopt as a gate.**

- Pure H gates lose to the existing momentum/regime gates on both
  strategies at both windows; the one positive cell
  (mai-dual-mom + h_dfa(w252)>=0.45 veto: +102.8%/0.91/-13.2% vs
  +75.1%/0.63/-20.9%) is window-fragile (W=126 reverses it) and
  in-sample-selected — it deserves a dedicated holdout card, not
  adoption here.
- As a descriptor the feature is honest and cheap: per-asset H
  distributions differ meaningfully (gold MR-leaning ~0.46-0.47, MAI
  trending ~0.56-0.57) and the series is already computed per-date for
  all panel assets.
- No registry/wiki promotion. If a future card wants the MAI candidate:
  freeze the rule `pos = dualmom AND h_dfa(mai,252)>=0.45`, score on a
  pre-registered holdout (post-2026-12-14 forward OOS via the
  set-paper lane, or a declared historical holdout), DFA estimator only.
