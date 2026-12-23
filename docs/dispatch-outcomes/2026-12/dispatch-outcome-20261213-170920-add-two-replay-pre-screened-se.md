# Dispatch outcome — vi-paper shadow variants cap6 + cap6+sector

Card: `vi-paper-shadow-variants-cap-n-6-sector-1da1b5`
Date: 2026-12-13

## What changed

`scripts/vi-paper.py` — extended the OPS-2304 shadow-book registry so
the next quarterly refresh (vi-paper-refresh timer, 2027-02-15 05:30
Asia/Bangkok) emits two new mark-only variant books alongside the
existing scorer-v2 / sector-cap2 books:

- **cap6** — `scorer: v1, top_n: 6`: top-6 of the live
  gate/quintile selection by score, ties -> sym order (deterministic).
  Matches `vi-paper-replay.py --cap-n` semantics (cap applied after
  the gate->quintile rule fires). EW weights via the existing
  mark-only `update_shadow`.
- **cap6+sector** — `scorer: v1, top_n: 6, sector_cap: 2,
  sector_src: "decay"`: score-desc scan accepting max 2 names per
  sector bucket until 6 picks; sector-cap rejects backfill by score
  regardless of sector so the book never starves. Sector map =
  `vi-sector-decay.py`'s `load_sector_map()` (run-2 scorecard
  `sector` field + `SECTOR_SUPPLEMENT` — the map behind
  `docs/reports/vi-sector-decay-2026-12-13.md`), with yahoo
  quoteType sectors filling names the decay map doesn't cover;
  unknown sector = per-symbol `?{sym}` bucket (cap never blocks on
  missing data).

New variant-registry fields: `top_n`, `sector_src`. New helpers:
`_score_order`, `_sector_bucket`, `_cap_top_n`, `_cap_top_n_sector`,
`_load_decay_sectors`, `_sector_dist`. `shadow_select` dispatches on
(top_n, sector_cap); the sector-cap-only path is byte-equivalent to
before (existing variants keep the pure yahoo map).

Report: the refresh `.md` shadow section gains a `sector mix:` line
per variant (picks, equal-weight %, rule, notes, NAV/period/cum,
vs-live diff were already emitted); the period JSON now carries
`top_n`, `sector_cap`, `sector_src`, `sector_dist` per variant —
variant definitions ride in each variant's `desc` for
reproducibility.

`docs/ssot/jobs/trading/2026-12-13-vi-paper-shadow-cap6-sector.yml` —
decision/runbook trail per dispatch convention.

## Live-selection safety

Untouched: `select_portfolio`/`_select_from_view` (live gate +
quintile fallback), `fetch_scores` (extra_scorers still just {"v2"}
— both new variants are scorer v1 so zero added scoring cost),
`rebalance`, costs, kill criteria, `vi-paper-monitor.py`. All new
logic runs only inside the shadow block after the live rebalance.

## Verification

- `py_compile` clean.
- Synthetic-row harness: cap6 truncates to top-6 score-desc; cap6+sector
  enforces 2/sector and backfills shortfall by score (never <6 when
  >=6 candidates exist); score ties resolve by sym; the
  sector-cap-only path unchanged (9 picks from 12 gate-passers);
  `_load_decay_sectors()` returns the 175-name merged map
  (SECTOR_SUPPLEMENT + run-2 scorecard); `_sector_dist` and
  `write_report` sector-mix rendering verified.
- First live emission is the Feb-15 refresh — the committed ledger
  predates the shadow feature entirely, so all five variants start
  at the nav0 baseline then; mark-only NAV accrues from the
  following refresh.

## How to verify after merge

1. `git log --oneline -3 -- scripts/vi-paper.py` shows this commit.
2. `python3 scripts/vi-paper.py status` on the exec checkout prints
   `shadow cap6:` / `shadow cap6+sector:` lines after the first
   post-merge refresh (or `ledger['shadow']` keys in
   `docs/reports/vi-paper-ledger.json`).
3. `docs/reports/vi-paper-<next-date>.md` shadow section shows
   `### cap6` and `### cap6+sector` blocks with picks, equal weight,
   sector mix, and vs-live diff.

lessons:
- Dispatch worktree path is easy to typo (`dispatch-wt-20261213-...`);
  a bad `write`/`edit` path silently creates a stray sibling directory
  outside the worktree — verify `pwd`/path before writing, and check
  `ls -d ~/CascadeProjects/dispatch-wt-*` for strays after file ops.
- vi-paper shadow variants never ran live yet (committed ledger has
  no `shadow` key) — the Feb-15 refresh is the first emission for ALL
  variants, not just the new ones; no backfill is possible or needed
  since books are mark-only forward NAV.
- `vi-sector-decay.py`'s `load_sector_map()` is import-safe (main
  guarded) and returns (map, src); reuse it via `_load()` rather than
  duplicating SECTOR_SUPPLEMENT — the evidence map stays single-source.
