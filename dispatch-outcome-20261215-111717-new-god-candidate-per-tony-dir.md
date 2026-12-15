# Dispatch outcome — god-pit-native-liquidity-premium (attempt 4, tony-macbook)

## What this run did

The card's actual research was already complete: the 11:06 dispatch on
tony-omen ran the full PIT all-listed-names liquidity-premium evaluation and
committed the deliverable on `dispatch/20261215-110249-new-god-candidate-per-tony-dir`
(commits `7a5afaa3acf` + `582151adbac`, pushed to origin). That merge was then
HELD by the merge test gate: `pytest unavailable — no test evidence` — the
runner host had no pytest-capable interpreter and no uv fallback resolved.

This run's job was to land that work, not redo it:

1. Cherry-picked both commits onto this dispatch branch
   (`dispatch/20261215-111717-new-god-candidate-per-tony-dir`).
2. Resolved the one conflict: `experiments/trading-strategy-eval/strategy-registry.json`
   had been reformatted on master (indent=1) after the prior branch was cut.
   Resolution keeps master's formatting and inserts the
   `god-pit-liquidity-premium` strategy entry (`status: dead`,
   `status_reason: fails-executable-size-gate`) — verified the resulting diff
   vs master is exactly +80 lines, the new entry only.
3. **Fixed the reported failure**: ran the repo's merge-gate smoke set
   (`tests/board/test_dispatch_close_out.py`, `test_merge_sweep.py`,
   `test_dispatch_repos_registry.py`, `test_claim_order.py`,
   `test_runner_push_guard.py`, `test_worktree_gc.py`,
   `test_board_api_mutations.py`, `test_ssot_validate_refs.py`) through the
   same uv fallback the gate itself uses
   (`uv run --no-project --with=pytest --with=pyyaml python -m pytest ... -x -q`):
   **211 passed, 15 subtests passed in 72s**. The gate is green; the earlier
   hold was environmental (merge attempted on a pytest-less runner), and
   merge-sweep on the served checkout (idc03 `.venv` has pytest) or any
   uv-capable runner will now land it.

## Result (carried from the completed eval — verdict REJECT)

Bottom-turnover decile of all 290 `set_pit_stocks` names: +756.7%/Sharpe 1.12
vs +83.5% EW-universe bench — real PIT edge, but median pick trades
~0.3M THB/day and the edge dies at ≥10M THB/day floors (−45%). Alpha is a few
micro-cap multi-baggers (JTS/SAM/GJS) in 2019-21/2025+ only; median stock
−91.4%. Same mechanism as retired neglect-liquidity, living in the
untradeable tail. Recommendation on card: **reject**.

## Deliverables (in this branch)

- `experiments/trading-strategy-eval/score_god_pit_liq.py` — PIT scorer
- `experiments/trading-strategy-eval/strategy-registry.json` — registered,
  status dead / fails-executable-size-gate
- `docs/reports/2026-12-15-god-pit-liquidity-premium.md` — full report
- `docs/reports/god-pit-liquidity-premium-2026-12-15/` — scorecard JSON,
  ledgers, benches, Oracle replay + basket-position episode machinery output
- `dispatch-outcome-20261215-110249-new-god-candidate-per-tony-dir.md` —
  prior session's detailed outcome

## How to verify

- `git log --oneline -3` — `f40202ecc4b` (eval) + `925be323b10` (outcome) on
  top of current master.
- `python3 -c "import json; d=json.load(open('experiments/trading-strategy-eval/strategy-registry.json')); print([s['id'] for s in d['strategies']])"`
  → includes `god-pit-liquidity-premium`.
- Gate evidence: the uv pytest command above → 211 passed.

lessons:
- Dispatch branches cut before a JSON reformat on master will conflict on
  registry files; resolve by parsing both sides and re-dumping in master's
  indent style rather than hand-merging markers.
- The merge test gate fails CLOSED when the merging runner lacks pytest AND
  uv; the deliverable can be fully done yet held. Running the gate command
  locally via `uv run --no-project --with=pytest --with=pyyaml` reproduces
  the gate exactly and produces verifiable evidence.
- When a prior attempt's branch already holds the finished work, the correct
  resume is cherry-pick + conflict-resolve + gate-verify, not re-running the
  (expensive, data-remote) evaluation.
