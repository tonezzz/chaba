# Dispatch outcome — vi-paper shadow book (rule variants)

Card: `vi-paper-shadow-book-run-rule-variants-i-b1cbb8` (ref OPS-2304;
relates DEV-2296 scorer v2, OPS-2303 narrative).

## What changed

`scripts/vi-paper.py` — every `refresh` now runs alternative selection
rules in parallel and marks hypothetical books, converting "wait 2
quarters then decide" into per-refresh comparative evidence:

- `SHADOW_VARIANTS` list of `{name, scorer, sector_cap}` — ships
  `scorer-v2` (vi-score.py scorer v2: cyclical penalty + moat fix +
  mid-cycle valuation, DEV-2296) and `scorer-v2-cap2` (v2 + max 2
  names per sector). Adding a variant = one dict.
- `fetch_scores` computes each needed scorer's score/gate/IV per name
  in-memory (`compute_metrics`/`score` are pure transforms — zero
  extra network) plus `assetProfile` sector/industry per row.
- `select_portfolio(rows, bars_map, scorer=, sector_cap=)` runs the
  SAME gate -> top-quintile rule under each variant; live call
  unchanged (v1 top-level fields, 4th return `cap_dropped`).
- `run_shadow_books()` rebalances a mark-only book per variant at
  `cost_rate=0` via the existing `rebalance()` (new param) against
  the same `bars_map`. State persists in `ledger['shadow'][variant]`
  = `{cash, positions(lots), nav_post, nav_date}` — no costs, no real
  cash, self-financing float only. Shadow-held symbols join the bars
  fetch set so marks stay fresh.
- Period JSON gains `period['shadow'][variant]` = rule, notes,
  n_selected, weight, nav_pre/post, ret, excess_vs_bench, cum_ret,
  selected[{sym,score,gate,sector}], dropped_by_cap,
  vs_live{added,removed}. The `.md` report gains a "Shadow books"
  section: NAV / cum ret / **cum-minus-live** / period ret / excess vs
  bench / diff-vs-live table + would-be picks. `status` prints shadow
  NAVs.
- `scripts/vi-score.py` — `QS_MODULES` += `assetProfile` (additive;
  no `score()` input reads it, v1 scores byte-identical). Cached
  fundamentals predating the module count as stale in
  `fetch_fundamentals_fresh` when a sector-cap variant is enabled, so
  sector data backfills on next refresh; names with no Yahoo profile
  are cap-exempt.

Trail doc: `docs/ssot/jobs/trading/2026-12-13-vi-paper-shadow-books.yml`
(design, evidence rule, verification).

## Result / verification

- `py_compile` clean; pre-commit SSOT validation passed on commit
  `8508fd5c0d2` (branch `dispatch/20261213-150206-...`, not pushed).
- Synthetic smoke: v1 top-quintile vs v2 gate selection, sector cap
  drops lowest-score over-cap names, shadow NAV/lot accounting
  round-trips; report section renders correctly.
- Live path untouched: same selection, same costs, same ledger keys —
  `ledger['shadow']` is purely additive (old ledgers gain it via
  `setdefault`). Did NOT run a real refresh (would double-write today's
  period and contaminate the live track).
- First shadow baseline lands on the next scheduled refresh (Feb-15
  per card timeline); meaningful cum-minus-live reads from the refresh
  after. OPS-2303 can consume `period['shadow']` for the quarterly
  shadow-vs-live line.

## Lessons

- Regenerating today's dated vi-paper report was NOT possible in the
  worktree — fundamentals/bars caches live in gitignored `data/` on
  the job host, so shadow evidence can only start at the next real
  refresh (by design, per the card's Feb-15 timeline).
- `assetProfile` was missing from `QS_MODULES`; caches written before
  a module addition need an explicit staleness check in
  `fetch_fundamentals_fresh` or sector data silently stays None.
