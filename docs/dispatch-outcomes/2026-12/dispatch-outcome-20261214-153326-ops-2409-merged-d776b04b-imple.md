# Dispatch outcome — vi-paper promotion review DELTA: auto-promote + notify

Card: `vi-paper-promotion-review-delta-auto-pro-819572` (OPS-2415),
attempt 2 (attempt 1 delivered nothing — this run lands the delta).

## What changed

Commit `d88e2e08930` on `dispatch/20261214-153326-ops-2409-merged-d776b04b-imple`
(4 files, +712/-38):

- `scripts/vi-paper.py` — the whole delta:
  - `PROMO_*` criteria values UNCHANGED (pre-registered); only the
    action on a fired bar changed, per constraint.
  - `ledger['live_selector']` persists the active selector (`'v1'`
    default or a `SHADOW_VARIANTS` id). `live_selector_spec()` +
    `live_select()` resolve/run it — a promoted variant reuses the
    shadow machinery (scorer view + sector cap + top-N).
  - Auto-promote decision runs PRE-selection each refresh
    (`promotion_review` on the pre-period ledger ->
    `apply_auto_promotion` -> best qualifier by Sharpe, cum-gap
    tiebreak, top one only) so the fired bar takes effect in that
    same refresh.
  - Kill-switch: `VI_AUTO_PROMOTE=0` env OR `AUTO_PROMOTE=False` ->
    recommend-only, no auto-switch.
  - Rollback: new `vi-paper.py selector` subcommand —
    `selector v1` reverts, `selector` prints, `selector <vid>` picks
    another variant. All variants keep running mark-only.
  - Events (promote/retire) notify ALL of: Telegram via
    `experiments/gold-thb-usd-causality/live/tg_send.py` (gold bot ->
    ChabaGold, ssh-idc03 relay fallback :8919), card comms on OPS-2409
    (`vi-paper-shadow-book-promotion-review-pr-fab7ac`) + DEV-2230
    (`vi-quant-hybrid-stock-framework-phase-0-77135e`) via board-api
    `/comment`, and a `## Promotion event` section in
    `docs/reports/vi-paper-<date>.md`. Plain-language bodies carry
    variant, numbers vs live v1, effective date, exact rollback
    command. Non-events send nothing. `VI_PAPER_NOTIFY_DRYRUN=1`
    prints payloads instead of sending (unit-check path).
  - Events also append to `ledger['promotion_events']`;
    `period['live_selector']` + `status` output show the selector.
- `tests/test_vi_paper_promo.py` — 8 tests, all pass: forced-criteria
  synthetic ledger -> two promote-candidates, best-Sharpe pick
  (v3-top6), selector swap + event, env+constant kill-switches,
  silent non-events, retire notify, and the DONE-WHEN dry-run
  emitting telegram + both card comms + report section (unit-level,
  NOT a real promotion).
- `docs/ssot/infrastructure/ssot.jobs.yml` — vi-paper-refresh note
  updated (no unit changes needed; delta is inside the script).
- `docs/ssot/jobs/analysis/2026-12-14-vi-paper-auto-promotion.yml` —
  decision/runbook trail.

## Verification

- `pytest tests/test_vi_paper_promo.py` — 8 passed.
- Real ledger (`docs/reports/vi-paper-ledger.json`): all 6 variants at
  0 tracked refreshes -> keep-racing, `pick_promotion_candidate` ->
  None, selector stays v1 — no false promotion on first post-merge run.
- `vi-paper.py selector` prints `live_selector: v1`; module + monitor
  import cleanly; both edited YAMLs parse.

## How to verify / operate

- `python3 scripts/vi-paper.py selector` — show live selector.
- `python3 scripts/vi-paper.py selector v1` — rollback (also the exact
  command embedded in every notice).
- `VI_AUTO_PROMOTE=0 python3 scripts/vi-paper.py refresh` —
  recommend-only mode.
- `VI_PAPER_NOTIFY_DRYRUN=1` + a forced event -> payloads on stderr,
  nothing sent (see test).
- First real promotion needs a variant at PROMO_MIN_REFRESHES=4
  tracked refreshes (~1y of quarterly runs).

lessons:
- ssot.jobs.yml notes are single-quoted YAML scalars — apostrophes
  and 'quoted' strings inside them break the file; validate with
  yaml.safe_load after editing.
- docs/ssot/jobs/analysis/*.yml files are real YAML (title/subtitle/
  icon/decision/ops keys), not markdown — match that shape for trail
  docs.
- vi-paper promotion decision must run PRE-selection to satisfy
  "becomes the live selector for that refresh" — the end-of-refresh
  review is too late for same-refresh effect.
