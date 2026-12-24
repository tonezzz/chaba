# Dispatch outcome — ssot-optimize-gate kanban card bloat race

## What changed

- `scripts/ssot-validate-all.mjs`: `kanban/cards/` is now exempt from **all** bloat checks — both the 350-line review thresholds and the 750-line hard thresholds. Non-bloat card warnings (Kanban request/review nudges, data-isolation scans) are unchanged.
- `docs/ssot/ssot.file-control.yml` and `docs/ssot/ssot.file-optimization.yml`: canonical policy/comments updated to match the validator behavior.
- `tests/test_ssot_validate_all.mjs` + `.github/workflows/ssot.yml`: added a node:test regression proving an oversized card emits no `Bloat:` warning while an ordinary SSOT file still hits the 750-line hard threshold; wired it into SSOT CI.
- `docs/ssot/jobs/kanban/2026-12-05-ssot-card-bloat-gate-race.yml`: decision trail for option (a), including rejected alternatives and residual risks.
- `evals/results/jev/code-decision-live.jsonl`: recorded the code-decision verdict (`gates-ood-suspect`; choice backend picked `exclude-card-bloat`, human review agrees).
- Drive-by fix: `docs/ssot/jobs/ops/2026-12-05-converge-consult-phase3.yml` had a YAML list item ending in `:` that made the full validator fail; changed `(12 tests):` to `(12 tests) covering`. Unrelated to the card-bloat fix but required for a green full SSOT run.

Committed on `dispatch/20261205-082521-observed-2026-12-04-pr-307-val` as `fix(ssot): exempt kanban cards from bloat checks`; not pushed.

## Result

Card comms growth can no longer create fresh `Bloat:` warnings for `kanban/cards/*.yml`, so post-branch kanban-commit writes cannot trip the optimize-gate baseline diff for line-count debt. The generated warnings pass confirmed **0** `kanban/cards` bloat entries while 22 non-card bloat warnings remained.

## How to verify

- `node --test tests/test_ssot_validate_all.mjs` — pass.
- `node scripts/ssot-validate-all.mjs` — full run: 12,296 files, 0 errors, 81 warnings.
- `python3 scripts/ssot-validate-refs.py` — 12,302 files parsed, no broken refs.
- `node scripts/ssot-optimize.mjs` — regenerated `reports/SSOT_OPTIMIZATION_WARNINGS.json` contained 0 `kanban/cards` bloat entries; the generated baseline was restored afterward and is not part of the commit.
- `node scripts/ssot-validate-all.mjs docs/ssot/kanban/cards/timer-alert-idc03-log-shipper.yml` — 4,370-line card validates with 0 warnings.

## Caveats

- Non-bloat kanban warnings are still gated. During verification the gate flagged three fresh non-bloat card hygiene warnings (`Kanban:` request/review nudges). They are a separate, smaller race class and were intentionally left unchanged.
- No `reports/SSOT_OPTIMIZATION_WARNINGS.json` baseline refresh was committed; stale card bloat entries in the old baseline are harmless because the gate only fails on current warnings absent from baseline.

lessons:
- `ssot-validate-all.mjs` embeds the real validator as a Python string; path exemptions must be inside that generated Python (`rel.startswith('kanban/cards/')`), not only in the JS wrapper.
- `node scripts/ssot-optimize.mjs` rewrites tracked `reports/SSOT_OPTIMIZATION_WARNINGS.json`; restore it unless intentionally refreshing the baseline, or unrelated board drift becomes accepted debt.
- `ssot-optimize-gate` only fails on current warnings absent from baseline; removing a warning class does not require committing a baseline refresh.
- In YAML job docs, a list item ending in `:` turns the following prose into an invalid mapping — write `(12 tests) covering`, not `(12 tests):`.
- Non-bloat kanban warnings (request shape, review nudges, data isolation) still gate and can recreate baseline races; they need their own decision if they prove noisy.
