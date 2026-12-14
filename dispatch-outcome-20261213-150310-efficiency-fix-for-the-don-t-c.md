# Dispatch outcome — vi-paper shadow books (OPS-2304)

## What changed

`scripts/vi-paper.py` (+~300 lines): every `refresh` now computes what
alternative rule variants WOULD have picked, alongside the untouched
live gate selection.

- `SHADOW_VARIANTS` list at top of file — currently:
  - `scorer-v2` — DEV-2296 scorer (cyclical penalty + moat fix +
    mid-cycle valuation), same gate rule (score>=60 & px<=0.77*IV,
    top-quintile fallback)
  - `scorer-v2-cap2` — v2 + max 2 names per sector
  - `scorer-v1-cap2` — live scorer + max 2 names per sector
  Adding a variant = one dict entry (`id`, `scorer`, `sector_cap`,
  `desc`).
- `fetch_scores` still computes live v1 exactly as before; each
  non-v1 scorer a variant needs adds `row['alt'][scorer] =
  {score, iv, gate}` via `compute_metrics(rec, 'v2')` +
  `score`/`intrinsic_value` with `scorer='v2'`. v1 metrics are NOT
  reused for v2 (v2 resolves revenue differently) so live scores stay
  identical.
- Selection genericised: `_select_from_view` applies the card's
  gate->top-quintile rule to any `{sym,score,gate}` view;
  `shadow_select` adds the optional greedy per-sector cap
  (score-desc; unknown sector -> unique bucket so cap never blocks on
  missing data). Sectors come from a lazy Yahoo `quoteType` fetch
  cached ~1y at `data/vi-paper/sectors.json` (only when a variant
  declares `sector_cap`).
- Shadow book is MARK-ONLY per spec: `update_shadow` grows
  `ledger['shadow'][id].nav` by the equal-weight mean total return of
  LAST refresh's picks (same convention as the benchmark), then resets
  to today's picks — no cash, no costs, no kill-criteria coupling.
  Last refresh's shadow names were added to the bars-fetch set so
  their marks exist.
- Outputs: `period['shadow']` in the period JSON (names, weight,
  nav, period_ret, cum_ret, vs_live add/drop diff); new "Shadow books
  — rule variants (mark-only)" section in the .md report; a
  shadow-vs-live block in the OPS-2303 narrative; `status` prints
  each shadow NAV. `new_ledger`/`method` document the shadow track.

Trail: `docs/ssot/jobs/trading/2026-12-13-vi-paper-shadow-books.yml`.

## Result / verification

- `python3 -m py_compile` clean; SSOT pre-commit validation passed.
- Unit smoke (no network): variant_view projection, sector-cap greedy
  drops, `update_shadow` baseline + second-refresh mark-to-market
  (period_ret = mean adjclose return of prior picks, NAV compounds),
  and `write_report` .md rendering of the shadow section — all pass.
- Live track untouched: shadow logic only reads `rows`/`bars_map` and
  writes `ledger['shadow']` + `period['shadow']`.
- First real picks land with the next quarterly refresh (card notes
  Feb-15 refresh or the one after). No scheduled job runs this script
  yet — first emission happens whenever the next refresh is run.

## How to verify

- `python3 scripts/vi-paper.py status` — prints shadow NAVs once the
  ledger has them.
- Next `vi-paper.py` refresh: check `docs/reports/vi-paper-<date>.md`
  "Shadow books" section and `vi-paper-ledger.json` `shadow` block.
- `git show ee38cb4e0ed` — the whole change.

lessons:
- vi-score.py `compute_metrics(rec, scorer)` is scorer-dependent
  (v2 resolves revenue via annualOperatingRevenue) — never reuse v1
  metrics for v2 scores or live scores silently change.
- f-strings with nested `.get('x', 0)` plus adjacent literal parens
  broke py_compile on this host's Python — hoist values into locals.
- Shadow mark-only NAV reuses the benchmark convention (mean total
  return of prior picks since last refresh) — keeps evidence
  comparable to live without any cash/cost machinery.
