# Dispatch outcome — trl-schema-and-registry (OPS-2598)

Card: `trl-schema-and-registry` · Program `trading-lifecycle` ·
Host: tony-dell · Branch `dispatch/25691215-193501-on-idc03-or-tony-dell-delivera`
Commit `5e7671cc4fd` (not pushed — merge-sweep owns it).

## What landed

TRL stage-0 foundation — a 9-stage gate pipeline
(IDEA→SCREEN→PIT→COST→BOOK→STRESS→VERDICT→PAPER→LIVE, 0-indexed so the
VERDICT artifact is `stage-6.json`):

- `docs/ssot/trading-lifecycle.yml` — stage definitions, declarative
  entry/exit gates, `trl-stage-artifact/v1` contract, graveyard gate
  (Weaviate `trading-verdicts` primary, registry+reports fallback until
  OPS-2581 lands), registry-writeback contract, cost-model version
  registry. SSOT-validated clean.
- `schemas/trading-stage-artifact.schema.json` — draft 2020-12 schema.
- `scripts/trading/trl_stage.py` — `stages` / `validate` / `gate` /
  `next` (emits board-api `/card` payload, deterministic id) /
  `registry-apply` (stage-6 verdict consume door: dry-run default,
  `--write` mutates, dead/retire/reject→active refused without
  `--allow-resurrect`, live entries refused, idempotent).
- `tests/test_trl_stage.py` — 29 unittests for gate + registry logic.
- 8 retrofit artifacts under `docs/reports/trading-lifecycle/` across
  the 3 exemplar cards, including stage-6 VERDICT records filed via
  the terminal-kill shortcut rule (candlestick screen-dead,
  mom6 stress-dead, sector-mom12 marginal).
- `strategy-registry.json` — all three exemplar verdicts **applied**
  through `registry-apply --write`: decision blocks
  (retire/reject/incubate-marginal), `evidence.trl_artifact`,
  `execution_notes` TRL lines. Statuses unchanged — the registry was
  already honest; the apply added TRL provenance. Verified idempotent.
- Report `docs/reports/trading-lifecycle/schema-2026-12-15.md` + job
  runbook `docs/ssot/jobs/trading/2026-12-15-trl-schema-registry.yml`;
  `ssot.index.yml` registration landed in the compaction commit.

## Verification

- `pytest tests/test_trl_stage.py` — 29 passed.
- `trl_stage.py validate`+`gate` on all 8 artifacts — pass; gate
  outcomes: dead→terminal, pass/marginal→advance, PAPER marginal
  correctly blocked on `min_paper_days` (1 < 63).
- `registry-apply` dry-run + `--write` on all three stage-6 artifacts;
  re-apply = verified no-op.
- `node scripts/ssot-validate-all.mjs` on all touched SSOT files —
  valid, zero warnings (file trimmed under the 350-line bloat
  threshold).
- Pre-commit hook: SSOT validation + ssot-optimize passed; fast pytest
  gate hit its 15s budget on the full `tests/` dir (warn-only by
  design — the suite is far larger than 15s; `test_trl_stage.py`
  itself passes in 0.2s).

## Notes for reviewers / siblings

- sector-mom12's stage-6 VERDICT is `marginal` on PIT+COST evidence;
  BOOK (stage-4) and STRESS (stage-5) artifacts are still owed — they
  fall *between* emitted artifacts so the retrofit rule doesn't cover
  them; documented in the report's known-gaps for the sweep (OPS-2599)
  to treat as owed work.
- `trl-sweep-job` / `trl-scoreboard-page` can now consume
  `docs/reports/trading-lifecycle/*/stage-*.json` + the registry
  `decision.trl_stage` fields.

lessons:
- `strategy-registry.json` is byte-mixed (literal UTF-8 AND `\uXXXX` escapes, one over-indented entry): a plain `json.dumps(indent=1, ensure_ascii=False)` rewrite produces ~60 lines of cosmetic diff — restore the original escapes/indent post-write when a verdict-only diff matters.
- `timeout 15 pytest` in the pre-commit fast gate does NOT kill pytest on this repo's suite (SIGTERM ignored?) — it hung >3min until SIGKILL; the gate is warn-only on timeout so killing the pytest PID unblocks the commit honestly.
- `trl_stage.py gate` exits non-zero for terminal/blocked verdicts by design — don't conflate with `validate` failures when scripting artifact checks.
- Terminal kills still need a stage-6 VERDICT artifact for registry writeback — the `shortcut_from` rule in trading-lifecycle.yml makes screen/stress kills file stage-6 dead, keeping the writeback path uniform.
