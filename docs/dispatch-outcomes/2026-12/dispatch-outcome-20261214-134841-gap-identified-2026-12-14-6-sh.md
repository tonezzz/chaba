# Dispatch outcome — vi-paper shadow-book promotion review (OPS-2409)

Card: `vi-paper-shadow-book-promotion-review-pr-fab7ac`
Branch: `dispatch/20261214-134841-gap-identified-2026-12-14-6-sh` — 1 commit (`37d234e91aa`), not pushed.

## What changed

`scripts/vi-paper.py` — the quarterly refresh job (KNB-2294) now emits a
**promotion-review block** every run, closing the gap where 6 shadow
variants (scorer-v2, scorer-v2-cap2, scorer-v1-cap2, v1-top6,
v3-nocheap, v3-top6) raced with no scheduled decision point:

- **Pre-registered criteria as constants** (`PROMO_MIN_REFRESHES=4`,
  `PROMO_WINDOW=4`, `PROMO_MIN_QUARTER_WINS=3`,
  `PROMO_RETIRE_GAP_PP=15.0`) with a comment block stating they are
  fixed before outcomes accumulate and changing them is a rule change.
- **`promotion_review(ledger)`** — pure read of `ledger['periods']`
  (deduped by date) + `ledger['shadow']` retired flags. Per variant:
  tracked refreshes, comparison quarters, wins over last-4 quarters,
  cum gap vs live in pp, Sharpe vs live, maxDD vs live, recommendation
  (`promote-candidate` / `keep-racing` / `retire`).
- **Windowed comparisons**: cum gap, Sharpe and maxDD are all computed
  over each variant's tracked dates only, re-based at window start —
  live's pre-tracking returns can't bias the race.
- **Retire is mechanical**: a `retire` recommendation flags
  `ledger['shadow'][id].retired=<date>` after the review; the NEXT
  refresh skips the variant in extra_scorers, sector fetch, bars `need`,
  and the shadow loop — it drops from refresh output while its final
  evidence stays in `ledger['periods']` and the review keeps showing
  it as `retire (since <date>)`.
- **Promotion stays human**: no code path promotes anything; a
  promote-candidate only goes live if Tony approves and the selector is
  swapped before the next refresh — never mid-quarter.
- **Surfaces**: `period['promotion_review']` in the JSON payload,
  `## Shadow promotion review` table in the .md, `### Shadow promotion
  review` subsection in the OPS-2303 narrative (with the
  multiple-comparison / winner's-curse honesty note), and a compact
  advisory list in `vi-paper.py status`.

Also: `docs/ssot/jobs/trading/2026-12-14-vi-paper-promotion-review.yml`
runbook + a PROMOTION REVIEW paragraph appended to the `vi-paper-refresh`
note in `docs/ssot/infrastructure/ssot.jobs.yml`. No exec/unit/commit-
helper changes — the block rides the existing report+commit path.

## Result / verification

- `py_compile` + `compileall` clean; SSOT pre-commit validation passed.
- In-worktree synthetic test (5-refresh ledger, no network):
  promote-candidate (4/4 wins, +gap, better Sharpe), keep-racing
  (0 wins / ~0 gap), and retire (-19.9pp gap) all classified correctly;
  retired-flag round-trip verified; `write_report` + `build_narrative`
  render both sections; JSON payload carries `promotion_review`.
- DONE WHEN satisfied by construction: with the current ledger (no
  shadow periods yet), the next refresh emits the block with all 6
  variants at `keep-racing` / 1 tracked refresh — machinery, not outcome.

## Caveats / follow-ups

- First live appearance: next scheduled `vi-paper-refresh`
  (2027-02-15 05:30 Asia/Bangkok) on tony-dell after merge — this is a
  script change riding an existing job, so no install step; the card's
  done-when is verified at that run's report.
- Shadow returns are gross of the 0.4% RT cost live pays — stated in
  the criteria semantics, report text, and runbook.
- Re-activating a retired variant = remove the `retired` flag in
  `ledger['shadow'][id]` (documented in code + runbook).

lessons:
- vi-paper promotion evidence needed windowed (re-based) comparisons — naive cum_ret-vs-cum_ret lets live's pre-tracking returns bias every variant's gap.
- `## Section` regex also matches `### Section` — when verifying markdown sections, anchor on the exact heading text.
- period dicts appended to ledger['periods'] are the same object later mutated — assigning period['promotion_review'] after append still persists it (and into the JSON payload).
