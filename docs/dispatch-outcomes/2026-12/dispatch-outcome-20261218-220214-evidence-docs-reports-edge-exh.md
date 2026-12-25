# Dispatch outcome — vi-paper-rank-shadow-variant (OPS-2566)

## What changed
Commit `8dc875da87e` on `dispatch/20261218-220214-evidence-docs-reports-edge-exh` (not pushed).

- `scripts/vi-paper.py`
  - `SHADOW_VARIANTS` += `v1-rank-q` (scorer v1 -> within-universe
    percentile of the v1 score output, gate `pct>=80` = top quintile,
    ~16 of ~80 names) and `v1-rank-top6` (same + `top_n: 6`, mirrors
    the `v1-top6` shape for a like-for-like rank-vs-absolute ablation).
  - New `pct` projection: `_pct_project()` inside `variant_view()`
    rewrites each row's score to its mid-rank percentile (0-100,
    below + half ties) over ALL scored rows and sets
    `gate = pct >= pct_gate` (default 80). `_select_from_view` then
    applies the stock gate/top-quintile/top_n rules to ranks, so the
    <5-gated fallback stays rank-consistent on small universes.
    Unknown projections raise ValueError.
  - `live_select()` v1 fast-path now also requires
    `not spec.get("projection")` — a promoted pct variant can no
    longer silently bypass the projection (latent bug for any future
    projected variant; plain v1 path unchanged).
  - New `seed-shadow` subcommand: seeds `ledger['shadow'][id]` for
    SHADOW_VARIANTS ids missing from the ledger — scoring +
    selection + `update_shadow` only; NO live rebalance, no
    positions/cash, no period entry, no report. Implements the
    2026-12-15 card-comms rule that new shadow variants must not sit
    unseeded until the next quarterly refresh.
  - Refresh `shadow_out` block now carries `projection`/`pct_gate`
    for evidence clarity.
- `tests/test_vi_paper_rank_shadow.py` — 7 tests (registration,
  percentile values/gate, tie mid-rank, top-quintile + top6
  selection, small-universe fallback, promoted-spec routing, v1
  default regression). All pass; existing `test_vi_paper_promo.py`
  still green (15 total).
- `docs/ssot/jobs/trading/2026-12-18-vi-paper-rank-shadow-seed.yml`
  — decision/runbook trail incl. semantics notes and the seeding
  procedure.

## Semantics note (deliberate approximation)
The card asked for "within-universe percentile of the scorer output
(v1 fields)" — implemented literally: percentile OF the v1 total
score over all ~80 scored rows. This is cheaper than but not
identical to the PIT study's metric-level re-ranking
(`vi-th-pit-book.py rank_scores`); if a rank variant earns promotion,
a metric-level rank scorer is a natural follow-up card. Both new
variants join the OPS-2409 promotion race like every shadow.

## Acceptance status
- Shadow appears in next refresh output + `ledger['shadow']`:
  automatic — the refresh shadow loop iterates SHADOW_VARIANTS;
  `period['shadow']` entries will carry `projection: "pct"`.
- Scoreboard: `vi-scoreboard.py` imports SHADOW_VARIANTS — variants
  show as `pending-seed` until `ledger['shadow']` is seeded, then
  `accumulating`. No scoreboard change needed.
- No live book changes: verified — live selector untouched; shadow
  path is mark-only by construction.
- REMAINING manual step (documented in the jobs yml + card comms):
  post-merge, run `python3 scripts/vi-paper.py seed-shadow` on the
  tony-dell exec checkout (`~/CascadeProjects/chaba`) and commit the
  ledger delta — otherwise tracking starts at the Feb-15 quarterly
  refresh (the exact gap the seed rule exists to close).

## How to verify
```
python3 -m pytest tests/test_vi_paper_rank_shadow.py tests/test_vi_paper_promo.py -q
python3 scripts/vi-paper.py seed-shadow --limit 8   # with VI_PAPER_LEDGER=/tmp/x.json
python3 scripts/vi-paper.py status                  # shadow list shows v1-rank-*
```
Offline `seed-shadow --limit 8` smoke (against a /tmp ledger) seeded
all 8 variants mark-only with the live book untouched; on the real
~80-name universe `v1-rank-q` selects exactly the top-16 by
percentile via the gate path.

lessons:
- vi-paper shadow variants are fully data-driven: adding a
  SHADOW_VARIANTS dict + a variant_view projection is the whole
  change; scoreboard/status/promotion machinery pick it up free.
- Any new projection on the variant spec MUST be excluded from
  live_select's v1 fast-path condition, or a promoted variant
  silently bypasses it.
- `VI_PAPER_LEDGER`/`VI_PAPER_REPORT_DIR` env overrides make
  vi-paper.py safely smoke-testable without touching the committed
  ledger — use them for seed/refresh dry runs.
