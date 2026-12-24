# Dispatch outcome — vi-score-recalibrate-phase-0-absolute-sc-e87e5a

**Verdict: WONTFIX — keep VI universe ~top-80-100.** The card's spec was
conditional ("IF mid-cap expansion is ever revisited ... otherwise close
as wontfix"). It is not being revisited: the 2026-12-14 audit
(`vi-mid-cap-universe-expansion-score-flag-080f5f`) closed expansion as
an honest negative, no live card/job pursues a larger VI universe, and
the only in-flight VI work is scorer-semantics shadow variants on the
same top-80. Spec steps (2)-(3) — recalibrate + re-run backtest/replay —
were therefore not executed; they only make sense if expansion is
actually planned.

Step (1) — the component-saturation diagnosis — WAS executed anyway
because it is cheap and offline, and it materially strengthens the
wontfix: a future revisit now starts at step (2) with the diagnosis
already done.

## What was done

- Confirmed no active expansion workstream (board scan: only this card;
  shadow-variant cards are scorer semantics on top-80, not universe).
- Wrote `scripts/vi-midcap-component-saturation.py` — rescores all 2548
  obs of the committed `vi-backtest-midcap150-2026-12-14.json` through
  the REAL `vi-score.score()` v1 (same `vi-paper-replay.build_m` path as
  the committed replay), splits tiers via the audit's committed
  2026-12-14 liq_rank map (reproduces n=2548 = 1378 core / 1170 mid
  exactly), and decomposes every component into sub-scores.
- Outputs: `docs/reports/vi-midcap-saturation-2026-12-25.{md,json}`,
  decision record `docs/ssot/jobs/analysis/2026-12-25-vi-midcap-saturation.yml`.

## Diagnosis findings (spec step 1 answer)

Mid70 absolute-score mean is +3.5pts over core80 (54.9 vs 51.4;
neutral-owner approx of audit's 58.5/54.7) and gate pass is higher
(7.1% vs 6.6%; audit 9.1%/8.8%). The inflation decomposes into exactly
two components:

- **profitability +0.103** — `sat(roe,0.20)`/`sat(roic,0.15)` ceiling
  rates roughly double in mid70 (roe_s>=0.95: 25% vs 12%; roic_s: 19%
  vs 9%). Small asset bases post mechanically higher returns on capital.
- **balance_sheet +0.112** — two thin-denominator saturations:
  `lev_s`=1.0 whenever net_debt/EBITDA<1 (mid-caps more often net-cash;
  ceiling 41% vs 19%) and `cov_s=sat(int_coverage,5)` where interest
  expense -> ~0 makes coverage explode (mean 113x vs 32x; ceiling 52%
  vs 35%).
- Offsetting: owner_alignment -0.052 (fewer consistent mid-cap dividend
  payers, div_s 0.74 vs 0.86); valuation does NOT inflate
  (earnings_yield actually lower, 7.6% vs 11.9%). moat ~flat (capex_term
  saturates ~60% at ceiling in BOTH tiers — the known flat v1 moat).

**Why this kills recalibrate-then-expand anyway:** within mid70 the
rank-score IC vs fwd_3 is 0.048 (vs 0.134 core80) and every component's
mid-tier IC is <=0.13 — the saturated ones are ~0 (profitability -0.02,
balance_sheet +0.02). The audit's negative mid70 quintile spreads are a
signal-absence result, not only threshold miscalibration.
Tier-normalizing the absolute score fixes WHO passes the gate but
cannot create return dispersion that isn't there; spec step (3)'s bar
(mid70 quintile spread >0 AND gate-pick fwd_3 > universe mean) would
very likely still fail. If expansion is ever revisited, candidate fixes
are listed in the jobs yml (tier-scaled sat() targets, cap
interest_coverage, explicit near-zero-EBITDA handling) — but the full
step-(3) gate including rank-score spread must be re-run first.

## Verification

```
python3 scripts/vi-midcap-component-saturation.py \
  --backtest docs/reports/vi-backtest-midcap150-2026-12-14.json \
  --audit docs/reports/vi-midcap-universe-2026-12-14.json \
  --out-prefix /tmp/check
# prints: n_obs=2548, core80 n=1378 gate%=0.066 score_mean=51.44,
#         mid70 n=1170 gate%=0.071 score_mean=54.95
```

## Caveats

- owners={} -> held_insiders=None -> ins_s=0.3 neutral (insider
  snapshot is host-local/gitignored, absent in dispatch worktrees);
  absolute gate rates read ~2pp below the committed replay, tier
  ordering and component gaps unaffected.
- Liquidity tiers use the audit's 2026-12-14 rank map; today's siamchart
  zip shows ~12 borderline names drifted to ranks 151-165 — immaterial.
- Single 2022-06..2026-09 window; relative tier gap is the robust part.

spec_coverage:
  - item: "(1) diagnose which Phase-0 components saturate for smaller asset bases"
    status: done
    note: "docs/reports/vi-midcap-saturation-2026-12-25.{md,json} + scripts/vi-midcap-component-saturation.py — profitability (ROE/ROIC sat ceilings) and balance_sheet (net-cash lev_s, thin-denominator int_coverage) identified as the saturating components"
  - item: "(2) recalibrate or tier-normalize the absolute score"
    status: not-done
    note: "conditional on mid-cap expansion being revisited — it is not; evidence says keep ~top-80-100. Also shown unnecessary-but-insufficient: mid70 signal IC ~0 regardless of calibration"
  - item: "(3) re-run vi-backtest --thai 150 + tier-split replay; require mid70 quintile spread >0 and gate-pick fwd_3 > universe mean"
    status: not-done
    note: "same precondition; existing committed runs already show mid70 spread negative (-1.9/-2.7/-4.5%) and gate-pick ~0%/qtr — the bar is not met today"

lessons:
  - "vi-backtest.py obs carry RANK-percentile components+score; the ABSOLUTE Phase-0 score only exists via vi-paper-replay.build_m+viscore.score() — don't confuse the two 'scores' when reading backtest JSONs"
  - "vi-paper-replay needs the host-local data/vi-paper/owner-snapshot.json (gitignored) — dispatch worktrees can still rescore with owners={} (ins_s=0.3 neutral), ~2pp gate-rate shift, tier conclusions unaffected"
  - "the audit JSON's coverage_audit.tier2_ranks_81_150.per_name carries the historical liq_rank map — reuse it for tier splits instead of re-deriving ranks from today's siamchart zip (turnover drift moved ~12 names past rank 150 in 11 days)"
  - "saturation in vi-score v1 concentrates in sat()-capped subscores on thin denominators: interest_coverage (no cap, explodes on ~0 interest), net_debt/EBITDA<1 -> lev_s=1.0, ROE/ROIC absolute targets — all size-biased toward small caps"
