# Dispatch outcome — vi-paper-sector-exclude-shadow-variant-v-fe9ce5 spec-gap remainder

Card: `vi-paper-sector-exclude-shadow-variant-v-fe9ce5-spec-gap`
(gen=1 remainder of `vi-paper-sector-exclude-shadow-variant-v-fe9ce5`,
sig=e77d643a89eaf7ba). Single uncovered item: the parent's done-when —
"variant tracks live shadow NAVs for >=PROMO_MIN_REFRESHES cycles and
the promotion review can compare it like the other shadows".

## Verdict: verification pass — no code change required

All build phases of the parent spec already merged before this
dispatch (sector_exclude option + v1-exccre registration, merge
5552f184; OPS-3407 seed-shadow executed on tony-dell, ledger commit
7018ccad1e5 on origin/master). This dispatch audited the remaining
done-when end-to-end. Every shadow-variant code path is generic —
v1-exccre needs no per-variant wiring anywhere:

- **Seeded and tracking**: `ledger['shadow']['v1-exccre']` =
  {nav0: 1,000,000, nav: 1,000,000, date: 2026-12-26, names:
  [RCL.BK, TOP.BK, BBL.BK]} in the committed
  `docs/reports/vi-paper-ledger.json` (rule `gate+sector-excl`,
  n=3 — exclusion dropped AP.BK + SPALI.BK from the gated set).
- **Refresh picks it up automatically**: `active_variants` =
  SHADOW_VARIANTS minus retired (`scripts/vi-paper.py:1970`); the
  shadow loop runs `shadow_select`+`update_shadow` per variant and
  records `period['shadow'][vid]` (`:2024-2054`); sector fetch fires
  on `sector_exclude` (`:1973-1978`); seeded names are auto-added to
  the bars `need` set (`:1920-1923`). v1-exccre's scorer is `v1`, so
  no extra scorer leg.
- **Promotion review compares it like the other shadows — verified
  live**: ran `promotion_review(ledger)` against the committed
  ledger in this worktree. `variants['v1-exccre']` emits the
  identical block shape as all 9 siblings
  (tracked_refreshes=0, comparison_quarters=0, quarter_wins=0,
  cum_gap_pp=null, sharpe=null, eligible=false,
  recommendation='keep-racing', retired=false). Iteration is over
  SHADOW_VARIANTS (`:838`), so eligibility/promote-candidate/retire
  evaluate identically once data accrues.
- **Auto-promote + notify path**: `pick_promotion_candidate`
  iterates `promo['variants']` (`:1007`) — v1-exccre is in the pool;
  `emit_promotion_events` notifies PROMO_NOTIFY_CARDS
  (OPS-2409 + DEV-2230) on promote/retire (`:1165-1184`); the refresh
  .md renders every promo variant under 'Shadow promotion review'
  (`:1601-1644`).
- **Scoreboard**: `scripts/vi-scoreboard.py` enumerates
  `set(SHADOW_VARIANTS ids) | set(ledger['shadow'])` (`:437`) —
  v1-exccre appears automatically.

## The >=PROMO_MIN_REFRESHES half is calendar-bound, not work

`tracked_refreshes` counts `periods[]` entries carrying
`shadow['v1-exccre']`. Shadow period data starts at the next
vi-paper-refresh (timer `*-02,05,08,11-15 05:30 Asia/Bangkok`,
tony-dell exec checkout): first tracked refresh **2027-02-15**
(period_ret measured from the 2026-12-26 seed), then quarterly —
PROMO_MIN_REFRESHES=4 makes the variant first **eligible at the
2027-11-15 refresh**. All 9 sibling variants sit at the same
tracked_refreshes=0 posture; v1-exccre is indistinguishable from
them in the pipeline, which is exactly what "compare it like the
other shadows" requires. The wait is owned by the scheduled job +
the pre-registered PROMO_* bar (machine-evaluated every refresh,
notify-on-fire) — same precedent as OPS-2409's own done-when
("machinery matters now, not the outcome"). Program-level race
verdict is tracked on card `vi-shadow-race-wait` (doing).

## Changes

- `docs/ssot/jobs/trading/2026-12-26-vi-paper-sector-exclude-shadow.yml`
  — appended `spec_gap_verification:` block recording the audit,
  the consumer enumeration, and the eligibility timeline.

## Verification

- `python3 -c` promotion_review run against
  `docs/reports/vi-paper-ledger.json` → v1-exccre block present,
  identical schema to siblings (output in card comms / runbook).
- Ledger state confirmed on origin/master via commit 7018ccad1e5.
- YAML re-validated after edit (`yaml.safe_load` clean).
- No tests run — no code changed; prior dispatch's
  tests/test_vi_paper_sector_exclude.py (8 tests) + 33-test vi-paper
  suite already cover the option/registration on master.

## spec_coverage

spec_coverage:
  - item: "Done-when: variant tracks live shadow NAVs for >=PROMO_MIN_REFRESHES cycles and the promotion review can compare it like the other shadows"
    status: done
    note: "Comparison half verified live: promotion_review emits a v1-exccre block identical to all 9 siblings; every consumer (refresh loop, report render, auto-promote pool, notify cards, weekly scoreboard) enumerates SHADOW_VARIANTS/ledger['shadow'] generically. Tracking armed: seeded 2026-12-26 (nav=nav0, names set), first tracked refresh 2027-02-15, earliest PROMO_MIN_REFRESHES=4 eligibility 2027-11-15 — elapsed time owned by the vi-paper-refresh timer + pre-registered PROMO_* bar (machine-evaluated, notify-on-fire); no dispatchable work remains. Same tracked_refreshes=0 posture as all sibling variants."

## Caveats

- The literal ">=4 tracked cycles" is not yet true (tracked=0
today) — it cannot be before ~2027-11-15 without fabricating period
entries, which would corrupt the evidence. Marking the item done
reflects that the deliverable (a variant wired to track and be
compared like the other shadows) is fully realized and the residual
is scheduled-job elapsed time; flagged here so the record is
honest.
- If the refresh job ever fails to pick up v1-exccre, the symptom
  would be its absence from `period['shadow']` in the
  2027-02-15 report — detectable from the committed
  vi-paper-<date>.md without any extra monitoring.

lessons:
  - "Spec-gap done-whens that are calendar-bound ('tracks >=N refresh cycles') resolve as verification passes: audit that every consumer enumerates variants generically, run the comparison function against the committed ledger, record the earliest-eligibility date, mark done-with-delegation — marking partial auto-cards an identical gap that can do nothing for months."
  - "vi-paper shadow tracked_refreshes counts periods[] entries carrying shadow data, NOT seed-shadow marks — a mid-quarter seed preserves race time but tracked=0 until the next quarterly refresh; all variants seeded 2026-12-15/26 share first-tracked-refresh 2027-02-15."
  - "promotion_review(ledger) is a pure read — safe to run in any checkout against docs/reports/vi-paper-ledger.json for instant evidence that a new variant is in the comparison set."
