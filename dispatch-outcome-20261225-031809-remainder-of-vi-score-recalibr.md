# Dispatch outcome — remainder of vi-score-recalibrate-phase-0-absolute-sc-e87e5a (spec-gap)

**Verdict: spec steps (2)+(3) EXECUTED — bar NOT met — mid-cap
expansion stays wontfix (keep VI universe ~top-80-100).**

This remainder dispatch covered the two items the 2026-12-25 02:52
dispatch declared not-done (it had closed wontfix on the spec's
escape clause after doing only step (1)). Rather than re-declare
wontfix — which would just re-trip the spec-coverage gate — both
items were run for real on the committed `--thai 150` obs.

## What was done

- **Step (2) — recalibrate/tier-normalize the absolute score.**
  New `scripts/vi-midcap-tier-recal.py` implements two parameter-free
  tier-normalizations per (score-date × liquidity-tier) cross-section
  over all 2548 obs of `vi-backtest-midcap150-2026-12-14.json`
  (tier split = the audit's committed liq_rank map: 1378 core80 /
  1170 mid70):
  - `tierpct-comp`: each of the 6 v1 components → within-tier
    percentile (average ranks), recombined with spec weights.
  - `tierpct-total`: the v1 absolute total → within-tier percentile
    ×100 (sanity check: quintile spreads identical to v1, as a
    monotonic transform must be — pipeline validated).
- **Step (3) — re-run + tier-split replay + spec bar.** The replay
  leg re-runs the REAL `vi-paper-replay.simulate` (gate score>=60 &
  price<=0.77·IV; all passers when ≥5 else top-quintile; EW; 0.4% RT)
  for {core80, mid70, all150} × {v1, tierpct-comp, tierpct-total} by
  shimmed `score_obs`; quintile spreads recomputed through
  `vi-backtest.compute_stats` on score-injected obs copies (rank-score
  column reproduces the audit's mid70 -1.9/-2.7/-4.5% exactly).
  Obs are PIT-frozen (score dates end 2026-09-30; annual-fundamentals
  lag already satisfied; last date's fwd_3 unmatured) — the committed
  --thai 150 run IS the spec's backtest input; a fresh fetch today
  would reproduce it.
- Outputs: `docs/reports/vi-midcap-tier-recal-2026-12-25.{md,json}`,
  decision record `docs/ssot/jobs/analysis/2026-12-25-vi-midcap-tier-recal.yml`.

## Results vs the spec bar

Bar = mid70 quintile spread >0 AND gate-pick fwd_3 > universe mean.

| leg | result |
|---|---|
| mid70 quintile spread | **FAIL every variant** — rank -1.9/-2.7/-4.5%, v1 -3.1/-5.3/-5.8%, tierpct-comp -4.0/-4.8/-7.0%, tierpct-total = v1 (3/6/12m) |
| mid70 gate-pick fwd_3 > universe mean | **FAIL every variant** — mid70-only sel_fwd_3 0.48%/-0.96%/-0.37% vs bench 0.86%/qtr (all periods); gate-dates-only -0.55%/-3.31%/-2.38% vs bench +1.55%/+0.07%/-1.60% |

**What recalibration DID fix:** the gate-rate inversion — mid70 pass
rate drops 7.09%→5.98% vs core80 6.6%→5.57% under tierpct-comp, and
mid70 gate-passers in the all150 book go from net-negative to
~breakeven (+0.0008/qtr, n=70). Fairness restored; edge not created.
The all150/tierpct-comp book shows +0.346 excess but tier attribution
shows it is a core80-picks story (core80 slots +3.3%/qtr, mid70 slots
+0.08%/qtr) within a single noisy window — mid70 adds nothing.

This confirms the saturation diagnosis: mid70 component ICs vs fwd_3
are ~0, so no monotone recalibration can produce positive quintile
spread — normalization just re-ranks noise (spread got MORE negative).

## Verification

```
python3 scripts/vi-midcap-tier-recal.py \
  --backtest docs/reports/vi-backtest-midcap150-2026-12-14.json \
  --audit docs/reports/vi-midcap-universe-2026-12-14.json \
  --out-prefix /tmp/check
# n_obs=2548; mid70 quintile spreads all negative; mid70 replay
# sel_fwd_3 < bench_3 under v1, tierpct-comp, tierpct-total.
```

## Caveats

- owners={} → ins_s=0.3 neutral (host-local insider snapshot absent in
  dispatch worktrees); all variants share inputs so comparisons hold;
  absolute gate rates ~2pp below the committed real-owner replay.
- tierpct gate>=60 re-bases the threshold to "top ~40% within tier" —
  intentional and disclosed in the report.
- Single 2022-06..2026-09 window; survivorship bias unchanged.

spec_coverage:
  - item: "(2) recalibrate or tier-normalize the absolute score"
    status: done
    note: "scripts/vi-midcap-tier-recal.py implements + evaluates two tier-normalized variants (tierpct-comp, tierpct-total) over all 2548 committed --thai 150 obs; docs/reports/vi-midcap-tier-recal-2026-12-25.{md,json}"
  - item: "(3) re-run vi-backtest --thai 150 + tier-split replay; require mid70 quintile spread >0 and gate-pick fwd_3 > universe mean"
    status: done
    note: "executed via vi-paper-replay.simulate tier-split replay + vi-backtest.compute_stats quintile spreads on the committed --thai 150 obs (PIT-frozen = the re-run input); bar evaluated and NOT met under every variant — mid70 quintile spread negative at 3/6/12m, mid70 gate-pick fwd_3 below universe mean; expansion stays wontfix per spec's own gate"

lessons:
  - "percentile-normalizing a score within tier is monotone per name only for total-score variants — tierpct-total quintile spreads are bit-identical to v1; component-level normalization is the one that changes ranking"
  - "vi-paper-replay.simulate resolves score_obs via module globals — monkeypatching replay.score_obs is a clean way to replay variant scorers without copying the sim"
  - "mid70-only replay numbers are contaminated by the top-quintile fallback (<5 gate-passers -> picks non-gated names); the gate-dates-only sel_fwd_3 view isolates true gate-picks — check dates_gate_rule before trusting mid70-only sel_fwd_3"
  - "spec-coverage gates don't understand conditional specs — for an 'IF X otherwise wontfix' card, executing the conditional steps for real is the only loop-proof close; the evidence then stands either way"
