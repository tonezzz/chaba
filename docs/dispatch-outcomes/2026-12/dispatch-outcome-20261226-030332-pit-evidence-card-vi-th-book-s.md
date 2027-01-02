# Dispatch outcome — vi-paper-sector-exclude-shadow-variant-v-fe9ce5

## What changed

`scripts/vi-paper.py` (2 commits on `dispatch/20261226-030332-pit-evidence-card-vi-th-book-s`):

- **`sector_exclude` variant option** in `shadow_select()` (commit
  122ce7a): after `_select_from_view` produces `sel`, rows whose
  sector label is in the variant's `sector_exclude` set are dropped —
  rule suffix `+sector-excl`, dropped names recorded in notes. Unknown
  or missing sector => **KEEP** (never exclude on missing data), the
  same `?sym`-unique-bucket convention `sector_cap` uses. Runs before
  `sector_cap`/`top_n` so those constraints see the post-exclusion
  book.
- **`v1-exccre` registered** in `SHADOW_VARIANTS`:
  `{"id":"v1-exccre","scorer":"v1","sector_cap":None,
  "sector_exclude":["Consumer Cyclical","Real Estate"]}` — mark-only
  shadow like all variants; promotion still gated by the
  pre-registered `PROMO_*` bar (the designed guard against acting on
  the single PIT window; rank-scorer reversal means this is v1-only
  evidence).
- **Plumbing**: `live_select` v1 fast-path now also requires no
  `sector_exclude` (a promoted v1-exccre can't silently bypass the
  exclusion — same latent-bug class as the OPS-2566 `projection`
  guard); sector-fetch triggers in `refresh` and `seed-shadow` fire
  on `sector_exclude` as well as `sector_cap`; `period["shadow"]`
  entries carry `sector_exclude`.
- **Runbook**: `docs/ssot/jobs/trading/2026-12-26-vi-paper-sector-exclude-shadow.yml`
  (commit e98f382) — decision record + post-merge seed instructions,
  same precedent as the OPS-2566 / vbt-rank shadow docs.
- **Tests**: `tests/test_vi_paper_sector_exclude.py` — 8 cases
  (registration, drop-known/keep-unknown incl. absent-map-entry,
  empty-sectors no-op, exclude-before-top_n and
  exclude-before-sector_cap ordering, promoted-spec routing,
  v1-default regression).

## OPS-3399 dependency

Already satisfied: `fetch_sectors()` assetProfile fix (commit
47dc9a0, `modules=assetProfile`, query1-first) is in this worktree's
history — merged upstream before this dispatch. `sectors.json`
self-invalidates the all-null quoteType-era cache on next fetch;
v1-exccre's presence makes `seed-shadow`/`refresh` call
`fetch_sectors`, so coverage arrives automatically.

## Verification

- `python3 -m py_compile scripts/vi-paper.py` clean.
- `python3 -m pytest tests/test_vi_paper_sector_exclude.py
  tests/test_vi_paper_rank_shadow.py tests/test_vi_paper_rankvbt_shadow.py
  tests/test_vi_paper_promo.py` — **33 passed**.
- `python3 scripts/vi-paper.py selector` loads and reports
  `live_selector: v1` (worktree ledger untouched).
- Live tracking itself is post-merge + multi-refresh by design — see
  spec_coverage.

## Follow-up filed

**OPS-3407** `vi-paper-seed-shadow-v1-exccre-on-tony-d-d60b1c` —
queued, host-pinned `tony-dell`, spec_verified + ansible-na stamped.
Runs `vi-paper.py seed-shadow` + `vi-paper-commit.sh` in the tony-dell
exec checkout post-merge so v1-exccre starts tracking ~7 weeks before
the 2027-02-15 quarterly refresh would self-seed it (precedent: the
2026-12-23 seed-shadow commit ba0a0f3 for the rank variants).

## Spec coverage

spec_coverage:
  - item: "(1) depends on OPS-3399 — fetch_sectors must return real Yahoo sectors (assetProfile) or sector_exclude resolves everything to None"
    status: done
    note: "OPS-3399 fix (47dc9a0, modules=assetProfile query1-first) already merged and present in worktree; fetch_sectors triggers now cover sector_exclude so the cache refetches on next seed/refresh"
  - item: "(2) add sector_exclude option to SHADOW_VARIANTS + shadow_select (drop sel rows whose sector is in the exclude set, '?sym'-unique-bucket convention for unknowns — unknown sector => KEEP, never exclude on missing data)"
    status: done
    note: "scripts/vi-paper.py shadow_select: post-_select_from_view drop on sel, unknown/missing sector kept, runs before sector_cap/top_n; covered by tests/test_vi_paper_sector_exclude.py"
  - item: "(3) register variant {\"id\":\"v1-exccre\",\"scorer\":\"v1\",\"sector_exclude\":[\"Consumer Cyclical\",\"Real Estate\"]} mark-only"
    status: done
    note: "registered in SHADOW_VARIANTS with PIT-evidence comment; mark-only shadow — live selector untouched, promotion still needs the PROMO_* bar"
  - item: "Done-when: variant tracks live shadow NAVs for >=PROMO_MIN_REFRESHES cycles and the promotion review can compare it like the other shadows"
    status: partial
    note: "promotion_review iterates SHADOW_VARIANTS so v1-exccre is comparable from the first tracked refresh; actual >=4-cycle tracking is inherently post-merge/multi-quarter — self-seeds at next refresh (2027-02-15) or earlier via OPS-3407 seed-shadow on tony-dell"

## Caveats

- Exclusion is a **post-selection drop on `sel`** (the card-specified
  mechanism). Identical to pre-selection universe filtering whenever
  the gate rule fires (sel = all gated names, no truncation); only the
  <5-gated top-quintile fallback diverges (quintile over full
  universe, excluded names dropped without backfill — conservative,
  fewer names). Documented in the jobs runbook.
- `live_select` fast-path guard means a *manually* promoted
  v1-exccre (`vi-paper.py selector v1-exccre`) would also honor the
  exclusion — correct, but promotion remains the PROMO_* bar's call.
- Auto-promote can eventually pick v1-exccre like any variant — that
  IS the designed forward-evidence path, not gating on the PIT
  window.

lessons:
  - "vi-paper shadow variants self-seed at the next refresh via update_shadow (first obs period_ret=None), but `seed-shadow` post-merge captures the interim returns as the first comparison quarter — on a quarterly cadence that is worth a whole refresh of race time; file the seed step as its own host-pinned card."
  - "Every new shadow-variant option needs THREE touch points beyond shadow_select: the live_select v1 fast-path guard, both sector-fetch trigger conditions (refresh + seed-shadow), and the period['shadow'] field echo — miss one and the option silently no-ops when promoted or live."
  - "POST /action {do:'queue', host:'<h>'} re-pins action.host even on an already-queued card — the /card create schema doesn't admit host."
