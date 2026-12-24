# Dispatch outcome — god-pit-native-liquidity-premium (attempt 5, conflict resolution)

## What this run did

The research was already complete and partially merged. Timeline:

- 11:06 dispatch (tony-omen) ran the full PIT all-listed-names
  liquidity-premium eval **and the corporate-action scrub re-run**,
  committing both on `dispatch/20261215-110619-new-god-candidate-per-tony-dir`
  (`6e4b3c715bc` + `dc79161ccfb`, pushed to origin).
- The raw-eval version had already landed on master earlier via the
  11:17 branch (`f40202ecc4b` is an ancestor of origin/master).
- merge-sweep then failed to land the 11:06 branch 4× — add/add
  conflicts vs master on the report MD, `pit-scorecard.json`,
  `pit-oracle-replay.json`, and `strategy-registry.json` (master had
  gained `mean-reversion` + mai `executable_proxy` + a re-formatted
  registry since the branch was cut).
- Tony answered the merge-conflict request: **"resolve — let devin
  resolve the conflict and land it ★"**. This run is that resolution.

## Resolution

Cherry-picked `6e4b3c715bc` + `dc79161ccfb` onto current master
(`7ffe8f52cb1`) in this worktree:

- `docs/reports/2026-12-15-god-pit-liquidity-premium.md`,
  `pit-scorecard.json`, `pit-oracle-replay.json` → took the branch
  (theirs) versions — they are the scrubbed, superseding analysis.
- `strategy-registry.json` → hand-spliced: kept **all** of master's
  newer content (mean-reversion strategy, mai executable_proxy,
  deferred_or_reference) and replaced only the
  `god-pit-liquidity-premium` object with the branch's scrubbed
  version (`status: reject`, `decision.outcome: recommend-reject`).
  Verified the diff vs master is a single hunk covering only that
  object; JSON re-validated.
- All scrub artifacts landed cleanly:
  `docs/reports/god-pit-liquidity-premium-2026-12-15-scrub/`
  (7 scrubbed ledgers + scrub-scorecard.json + run.log),
  `experiments/trading-strategy-eval/scrub_god_pit_liq.py`,
  `docs/ssot/jobs/experiments/2026-12-15-god-pit-liquidity-premium.yml`.

## Gate evidence

Merge-gate smoke set via the gate's own uv fallback
(`uv run --no-project --with=pytest --with=pyyaml`):
`tests/board/test_dispatch_close_out.py test_merge_sweep.py
test_dispatch_repos_registry.py test_claim_order.py
test_runner_push_guard.py test_worktree_gc.py
test_board_api_mutations.py` → **212 passed, 15 subtests passed in 79s**.

## Result (carried — verdict: REJECT, Tony already answered "reject")

Raw bottom-turnover decile of all 290 `set_pit_stocks` names:
+756.7%/Sharpe 1.12 vs +83.5% EW bench — but ~90% was a
corporate-action artifact (unadjusted par changes; `set_pit_stocks`
prices are NOT split-adjusted). After the |ret|>0.35 scrub applied
identically to strategy and benches: decile +75.8% vs +2.4% bench
(Sharpe 0.40) — a real but tiny edge living entirely in
sub-1M-THB/day names; 1M floor ~flat, ≥5M floors negative,
2025-end subperiod −35.1% vs −9.8% bench. Same mechanism as retired
neglect-liquidity, in the untradeable tail. Tony's verdict request
was already answered **reject**; registry records
`recommend-reject`.

## Deliverables on this branch

- Scrubbed eval commit `cb47316658b` (report, scrub dir, scorer,
  registry entry, jobs yml)
- Prior outcome doc `dispatch-outcome-20261215-110619-...md`
  (commit `14eb291748f`)
- This outcome doc

Already on master from earlier merges: raw scorecard/ledgers/Oracle
artifacts, `score_god_pit_liq.py`, registry entry (now superseded by
the scrubbed version here), wiki `Reports:Trading-Strategy-Evaluation-Program`
revid 1774 benchmark-table update (verified by the 11:06 run).

## How to verify

- `git log --oneline origin/master..HEAD` → 3 commits.
- `git diff origin/master -- experiments/trading-strategy-eval/strategy-registry.json`
  → single hunk, god-pit entry only.
- `python3 -c "import json;[json.load(open(p)) for p in
  ['experiments/trading-strategy-eval/strategy-registry.json',
  'docs/reports/god-pit-liquidity-premium-2026-12-15/pit-scorecard.json',
  'docs/reports/god-pit-liquidity-premium-2026-12-15-scrub/scrub-scorecard.json']]"`
- Report: `docs/reports/2026-12-15-god-pit-liquidity-premium.md`.

## Notes

- Stale open merge-conflict requests (`merge-conflict-2/3/4`) on the
  card are duplicates of the answered `merge-conflict`; landing this
  branch moots them — merge-sweep/board-api should clear them on
  close.
- `set_pit_stocks` being unadjusted for corporate actions is now a
  documented caveat affecting ALL all-listed-names backtests, not
  just this one — worth a registry-wide note if not already captured
  (the jobs yml + report document it for this card).

lessons:
- When a dispatch branch conflicts because master gained unrelated
  entries in the same JSON registry, splice only the target object
  textually — a full json.load/dump re-encodes the whole file and
  creates diff noise (this file mixes \\uXXXX escapes and raw UTF-8).
- Add/add conflicts on report artifacts mean two dispatches produced
  the same paths; check `git merge-base --is-ancestor` first — the
  superseding run's version is usually the one to keep wholesale.
- Tony's "resolve and land it" answer to a merge-conflict request is
  the signal to cherry-pick the held branch's commits and resolve by
  hand in a fresh dispatch worktree — do not re-run the evaluation.
