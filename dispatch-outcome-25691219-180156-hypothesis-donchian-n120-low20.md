# Dispatch outcome — trading-donchian-overlay-on-incubate-books (OPS-2708)

## What was done

Scored the Donchian n120-low20 / n55-low20 flat-gate overlay on incumbent
incubate books under the phase-1 frozen contract, after registering all
variants in `strategy-registry.json` before first score.

- New scorer `experiments/trading-strategy-eval/donchian_overlay_eval.py`
  — reuses frozen `trendline_eval.donchian_position` (T1 state machine
  verbatim), `score_wave1` MAI machinery, and the
  `regime_overlay_eval` sector-book primitives (copied inline because
  that module pulls `pywt` via `spectral_screen`, an undeclared dep).
- 8 cells scored: O1 ×4 (idx-set100 gate on sector-mom12 mark-only +
  stock-basket), O2 ×2 (idx-mai gate on mai-dual-momentum), O3 ×2
  (per-name cohort Donchian on basket-ew).
- Deliverables: `docs/reports/trading-strategy-eval/donchian-overlay-2026-12-19.{md,json}`
  + 8 per-cell ledgers in `donchian-overlay-2026-12-19/`.
- Registry: `cumulative_scored_variants` 1151→1159, `donchian-overlay`
  entry status → `incubate-paper` with scored verdicts, pending
  pre-registration consumed.
- Card comms posted on this card + survivor note on parent
  `trading-trendline-god-family` for the tournament ledger.

## Result

Hypothesis **partially confirmed**: 4 incubate-forward / 4 reject /
0 candidate.

- idx-set100 gate is the only winner — mark-only keeps 72–81% of
  return, maxDD improves 14–17pp, Sharpe +0.05–0.07, and the post-2021
  split-half flips from −3.7% to +18.5%/+22.7%. Basket-n55 also
  forward (62% keep, +8.7pp DD, Sharpe 0.657). n55 > n120 throughout.
- idx-mai gate rejected — redundant on the self-timing dual-momentum
  book (Sharpe down, ≤2.4pp DD gain).
- O3 rejected — ungated basket-ew cohort incumbent is degenerate
  (−1.73%/10.6y); per-name gate improves it absolutely but NW-t
  insignificant and gated book sub-scale.
- Deviation flagged: O3's registered trigger (≥90% keep + ≥10pp DD
  cut) was NOT met (best 81%); it ran under a broader scorer rule —
  recorded in the JSON `o3` block and MD §5, trials counted (conservative).

## How to verify

```
python3 experiments/trading-strategy-eval/donchian_overlay_eval.py \
  --data /home/tony/CascadeProjects/chaba-data/gold-thb-usd-causality/data \
  --out docs/reports/trading-strategy-eval --o3
```

Base reproduction sanity is printed by the scorer (mark-only +362.69%
vs canonical +362.7%, basket +339.37% vs +339.4%, MAI +75.09%).

## Lessons

- `np.array(list_of_pandas_Timestamps)` yields object dtype under this
  env's numpy — `np.searchsorted` vs datetime64 `cal.values` raises
  TypeError inside frozen `trendline_eval` helpers; re-key cohort dicts
  with `np.datetime64` scalars (`pd.DatetimeIndex(...).values`) to fix
  without touching the frozen scorer.
- Verdict math on drawdown: `maxdd_pct` is negative — "cut" is
  `gated − base` (less negative = improvement); an early sign flip
  produced bogus rejects before correction.
- argparsing help strings treat `%` as format char — write `%%`.
- Conditional-variant triggers must be rechecked against the REGISTERED
  quantitative bar, not a looser scorer-side rule — the O3 deviation
  is documented in the scorecard `o3` block.
