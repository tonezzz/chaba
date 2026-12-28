# Dispatch outcome — vi-shadow-race-wait: re-register + seed dividend-owner / v1-no-quality

Card: `vi-shadow-race-wait` (OPS-3304), branch
`dispatch/25691228-144718-problem-ask-two-evidence-backe`, commit
`2087a66183d`.

## Root cause (confirmed, not assumed)

The 2026-12-25 registration Tony noted in card comms lives on
`origin/lead/vi-cards-20261225` as commit `6ba1ac52005` — and that
branch is **NOT merged** to master (`git merge-base --is-ancestor`
= false). So `SHADOW_VARIANTS` never gained the entries and the two
scorers never entered `ledger['shadow']`. This dispatch re-lands the
registration on a dispatch branch (merge-sweep will carry it to
master).

## What changed

- `scripts/vi-paper.py` — two `SHADOW_VARIANTS` entries appended:
  `dividend-owner` and `v1-no-quality`, both `scorer`-string variants
  with `sector_cap: None`. No new option keys → none of the three
  extra touch points apply (live_select fast-path already keys on
  `scorer=="v1"` + absent options; sector-fetch triggers only fire on
  sector_cap/sector_exclude; period['shadow'] echo already carries
  scorer/sector_cap). Scorer implementations already committed in
  `vi-score.py` (`--scorer` choices include both).
- `docs/reports/vi-paper-ledger.json` — +39 lines, shadow block only:
  - `dividend-owner`: nav0=nav=1,000,000 THB, date 2026-12-28,
    rule=gate, 9 names (TOP, IRPC, PTTGC, BBL, SAWAD, RCL, SPALI, AP,
    IVL .BK)
  - `v1-no-quality`: nav=1M, rule=top-quintile (gate produced 4 <5 →
    standard fallback), 16 names (PTTEP, SPRC, PTT, TFG, THAI, AMATA,
    OR, TOP, ...)
- `docs/ssot/jobs/trading/2026-12-28-vi-shadow-race-wait.yml` — trail
  doc (decision/verification/promotion path).

Seed ran `python3 scripts/vi-paper.py seed-shadow` **in this
worktree** with `data/{vi-score,vi-backtest,vi-paper}` symlinked to
the tony-dell exec checkout's warm caches — same caches the quarterly
job uses. 79/79 names scored and barred (THCOM.BK no price, same as
the 2026-12-26 v1-exccre seed). No period entry, no rebalance, no
report — mark-only by design; live book/selector untouched.

Deliberately NOT ported from the lost commit: `v1-minhold2` (card
vi-turnover-target OPS-3298 — needs `enforce_min_hold` machinery) and
the `vi-evaluate.py` BASE_COST change (OPS-3297). Those belong to
their own cards; `lead/vi-cards-20261225` remains unmerged.

## Verification

- Ledger: `shadow['dividend-owner']`/`['v1-no-quality']` present,
  nav==nav0, dates 2026-12-28; `periods` still 2 (last 2026-12-13),
  positions/cash untouched — diff is +39 shadow lines only.
- `vi-paper.py status` lists both ids in promotion review as
  "keep-racing — 0 refreshes".
- `pytest tests/ -k 'vi_paper or shadow'` → 81 passed, 1 skipped.
- Downstream surfaces pick the seeds up automatically:
  `period['shadow']` echo at next refresh .md, and weekly
  `vi-scoreboard.py` reads `ledger['shadow']` (vi-scoreboard-weekly
  job, Sun 06:00).

## Forward path (steps 3–4 of spec — future-dated)

- First tracked `period_ret` lands at the **2027-02-15** quarterly
  refresh (vi-paper-refresh, tony-dell exec checkout). Quarterly
  cadence → earliest PROMO_MIN_REFRESHES=4 eligibility ~**2027-11-15**.
- The pre-registered PROMO_* bar is unchanged and `promotion_review`
  runs automatically every refresh; AUTO_PROMOTE=True switches
  `live_selector` the same refresh a bar fires (VI_AUTO_PROMOTE=0
  vetoes). Retire flags apply mechanically at <-15pp cum gap.
- The 2027-02-15 verdict (compare shadow NAV vs live v1; promotion
  card or retire/diagnose) remains this card's open spec — declared
  not-done below so the sweep cards the remainder rather than
  silently closing it.

## spec_coverage

- item: "(1) re-register dividend-owner and v1-no-quality as SHADOW_VARIANTS entries (scorer-only, mark-only, sector_cap None) in scripts/vi-paper.py"
  status: done
  note: commit 2087a66183d adds both entries; scorer code already in vi-score.py; no selector/option-key changes.
- item: "(2) seed via vi-paper.py seed-shadow so they accumulate forward evidence from the next refresh"
  status: done
  note: seed-shadow run in worktree vs exec-checkout caches; ledger['shadow'] seeded 2026-12-28, committed on dispatch branch — lands on master via merge, no post-merge seed card needed.
- item: "(3) at the 2027-02-15 refresh compare shadow NAV vs live v1"
  status: not-done
  note: future-dated — first period_ret accrues at the 2027-02-15 refresh automatically; comparison is the promotion_review block in that refresh's report/ledger.
- item: "(4) if either beats live for 3-4 consecutive refreshes per the pre-registered PROMO bar, file a promotion card; else retire/diagnose"
  status: not-done
  note: future-dated — PROMO_MIN_REFRESHES=4 → earliest eligibility ~2027-11-15; AUTO_PROMOTE already switches live_selector when the bar fires; this card stays open as the verdict tracker.
- item: "Acceptance: variants appear in ledger['shadow'] / next refresh .md and weekly vi-scoreboard"
  status: done
  note: ledger['shadow'] entries committed; period['shadow'] echo and vi-scoreboard both read the same sources — automatic at next run.
- item: "Acceptance: promotion decision documented at 2027-02-15"
  status: partial
  note: decision machinery is automatic (promotion_review + auto-promote + retire flags); the human-readable verdict write-up is the not-done remainder above.
- item: "Constraints: advisory only — MUST NOT touch live vi-score.py or vi-paper.py selector; shadow variants mark-only"
  status: done
  note: diff touches only SHADOW_VARIANTS list + ledger shadow block + trail doc; vi-score.py untouched; no costs/cash/period in seed.

## lessons

- `seed-shadow` CAN run inside a dispatch worktree: symlink
  `data/{vi-score,vi-backtest,vi-paper}` to the exec checkout's caches
  (`~/CascadeProjects/chaba/data/*` on tony-dell) and the ledger delta
  commits with the branch — no separate post-merge seed dispatch
  needed (the v1-exccre flow needed one only because registration and
  seed were split across two dispatches).
- `vi-paper.py status` calls `fetch_bars_map(..., refresh=True)` — it
  refetches bars for every tracked name and writes them under
  `data/vi-backtest/`; in a worktree without the symlink that means a
  cold ~80-name Yahoo fetch (it created `data/vi-backtest/bars/`
  here). Symlink first, or expect the fetch.
- The "three touch points" pitfall (live_select fast-path, both
  sector-fetch triggers, period['shadow'] echo) applies only to NEW
  variant OPTION keys — pure scorer-string variants need zero extra
  wiring; `live_select` already falls through to `shadow_select` for
  any `scorer != "v1"`.
- Lost-work check that worked: `git log --all -S <variant-id> --
  scripts/vi-paper.py` + `git merge-base --is-ancestor
  origin/<branch> HEAD` found the unmerged lead-branch commit in one
  step — card comms claiming "code landed" should always be verified
  against master, not the branch.
