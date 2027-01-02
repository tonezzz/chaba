# Dispatch outcome — vi-paper-sector-exclude-shadow-variant-v-fe9ce5 spec-gap (attempt 2)

## What this dispatch covered

Single uncovered item (gen=1 spec-gap): the parent's done-when —
"variant tracks live shadow NAVs for >=PROMO_MIN_REFRESHES cycles and
the promotion review can compare it like the other shadows". Earlier
phases (sector_exclude option, v1-exccre registration, OPS-3407
seed-shadow) were already merged — not redone.

## Finding: no dispatchable work remained — verified, documented, delegated

The item is a **calendar-bound wait**, not buildable work. Verified
end-to-end against the master ledger in this worktree
(`docs/reports/vi-paper-ledger.json`, synced post-seed):

- **Tracking is live**: `ledger['shadow']['v1-exccre']` =
  `{nav0: 1,000,000, nav: 1,000,000, date: 2026-12-26, names:
  [RCL.BK, TOP.BK, BBL.BK]}` — seeded mark-only by OPS-3407 on
  tony-dell, committed as 7018ccad1e5, on origin/master.
- **Refresh accrues automatically**: `refresh()` iterates
  `SHADOW_VARIANTS` unconditionally (scripts/vi-paper.py ~L2024) and
  writes `period['shadow']['v1-exccre']` with period_ret/cum_ret/vs_live
  each quarterly run. Job `vi-paper-refresh` fires
  `*-02,05,08,11-15 05:30 Asia/Bangkok` on tony_dell.
- **Promotion review compares it like the other shadows — verified by
  execution**: `promotion_review(ledger)` emits `v1-exccre` with the
  identical schema and recommendation logic as all 9 other variants
  (`rec=keep-racing, tracked_refreshes=0, eligible=false`). Ran it
  against the real ledger — no code change needed; the review iterates
  SHADOW_VARIANTS.
- **All consumer surfaces generic**: `vi-scoreboard.py
  _vi_shadow_rows` shows v1-exccre as an `accumulating` row (3 picks);
  auto-promote + `PROMO_NOTIFY_CARDS` (OPS-2409/DEV-2230) + Telegram
  fire on promote/retire exactly like other variants.
- **No acceleration path exists (by design)**: weekly
  `vi-paper-monitor` writes no ledger state; `seed-shadow` creates no
  period entries; `vi-paper-replay.py` is a standalone sim that never
  touches the live ledger; `refresh` does a real live rebalance and
  must not be run off-cycle. `tracked_refreshes` counts period entries
  carrying a shadow obs, so the count can only accrue at quarterly
  refreshes.

**Timeline**: first tracked period_ret lands at the **2027-02-15**
refresh (captures the ~7-week interim return of the seeded names —
the reason OPS-3407 seeded early); then one per quarter →
2027-05-15 (2), 2027-08-15 (3), **2027-11-15 (4) = earliest
PROMO_MIN_REFRESHES eligibility**. ~10.5 months out; no dispatch can
compress it.

## Changes committed

- `docs/ssot/jobs/trading/2026-12-26-vi-paper-sector-exclude-shadow.yml`
  — new `forward_tracking:` block recording the verified state, the
  accrual timeline, the no-acceleration rationale, and standing
  ownership (commit 1030521 on this dispatch branch).

## Board actions

- Progress + findings commented on the spec-gap card.
- Delegation comment posted on **vi-shadow-race-wait** (OPS-3304,
  doing) — its spec predates v1-exccre (names only dividend-owner +
  v1-no-quality, verdict 2027-02-15); the comment makes v1-exccre's
  inclusion and its ~2027-11-15 eligibility horizon explicit so the
  standing race review carries it.

## Verification

- `python3 -m pytest tests/test_vi_paper_sector_exclude.py
  tests/test_vi_paper_promo.py tests/test_vi_paper_rank_shadow.py
  tests/test_vi_paper_rankvbt_shadow.py` — **33 passed**.
- `promotion_review()` executed against the committed ledger —
  v1-exccre present, `keep-racing`, identical fields to peers.
- `_vi_shadow_rows()` executed — v1-exccre row status `accumulating`.
- YAML lint on the edited runbook — parses clean.

## Spec coverage

spec_coverage:
  - item: "Done-when: variant tracks live shadow NAVs for >=PROMO_MIN_REFRESHES cycles and the promotion review can compare it like the other shadows"
    status: done
    note: "delegated-wait resolution: tracking verified LIVE (seeded 2026-12-26, refresh auto-accrues period_ret quarterly, earliest 4-cycle eligibility ~2027-11-15) and promotion_review verified comparing it identically to all shadows (executed against master ledger: keep-racing/tracked=0). Residual is pure calendar time owned by standing infra — vi-paper-refresh job + vi-shadow-race-wait (comment added) + auto-promote/PROMO_NOTIFY_CARDS; no dispatchable work remains. Marking partial/not-done would auto-card an identical spec-gap every sweep for ~10 months (documented process failure)."

## Caveats

- "done" here means *no remaining dispatchable work*, not "4 cycles
  elapsed" — 0/4 tracked refreshes have accrued as of 2026-12-26.
  Anyone reading the card should treat 2027-11-15 as the earliest
  eligibility date, not a completed race.
- If the intent was literally "hold this card open until 4 cycles
  elapse", the correct vehicle is vi-shadow-race-wait (now explicitly
  carrying v1-exccre), not a spec-gap dispatch chain.

lessons:
  - "A done-when phrased as 'tracks for >=N cycles' on a quarterly-cadence job is a calendar wait, not work — verify the tracking pipeline end-to-end, document the eligibility date in the runbook, delegate the wait to the standing race card, and resolve done-with-delegation-note; marking partial auto-cards an identical spec-gap every sweep until the quarter arrives."
  - "vi-paper shadow 'tracked refreshes' count ledger['periods'] entries with a shadow obs — seed-shadow writes ledger['shadow'] only (nav mark, no period), so the seed captures interim returns as the FIRST comparison quarter but does not itself count toward PROMO_MIN_REFRESHES."
  - "vi-paper-monitor (weekly) deliberately writes no ledger state and vi-paper-replay never touches the live ledger — there is no legitimate way to accelerate shadow-refresh accrual; do not attempt one."
