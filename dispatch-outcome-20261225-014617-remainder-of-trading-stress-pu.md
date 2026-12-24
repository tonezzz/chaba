# Dispatch outcome — trading-stress-puzzle-replay-suite spec-gap remainder

Card: `trading-stress-puzzle-replay-suite-spec-gap` (parent
`trading-stress-puzzle-replay-suite`, OPS-2715; contract target
OPS-2712 phase 3 / `trading-meta-policy-chess-layer`).

Uncovered item delivered: **"meta-policy oracle bound (OPS-2712 phase
3) must include per-episode breakdown."** The prior dispatch left this
`partial` because phase 3 itself is unimplemented (meta-policy card
still backlog) — it had delivered the requirement as prose only
(catalog `meta_policy_contract` block + KB note + card comment). This
run made the contract **executable and enforceable**: the per-episode
breakdown is now a produced artifact schema with a producer subcommand
and a validator that fails CI-style on violation, so the phase-3
implementer cannot ship an oracle bound that drops episodes or uses a
regime-less tape.

## What changed

- `experiments/trading-strategy-eval/stress_replay.py` (+293 lines):
  - `oracle-bound` subcommand — emits the canonical
    `meta-policy-oracle-stress/v1` artifact: `policies.<name>.episodes{}`
    per catalog id (net_ret_pct, maxdd_pct, turnover_pct, regime_flips,
    bench_corr — same metrics as the replay harness) plus an embedded
    `contract_check`; exits 1 on violations. `--tape NAME=PATH`
    repeatable, `--tape-map`, `--md` supported.
  - `check-oracle-bound` subcommand — validates ANY artifact JSON:
    recursively locates episode-id-keyed breakdown maps
    (`policies.*.episodes`, top-level `episodes`,
    `stress_episodes.episodes`, `tapes.*.episodes`, lists of
    `{episode_id}` records), then enforces: every catalog id present;
    `ok` episodes carry numeric `net_ret_pct`/`maxdd_pct`;
    `regime_flips` non-null (the meta-policy tape MUST carry a
    regime-label column — whipsaw must be countable); `no-coverage`/
    `partial` and honest nulls (turnover, flat-book bench_corr) are
    warnings, not failures. Exit 1 on violations.
  - `build_catalog()` `meta_policy_contract` gained `artifact` +
    `enforcement` keys naming the schema and both commands.
- `experiments/trading-strategy-eval/stress-episodes.json` —
  regenerated via `build-catalog`; verified diff is contract-block-only
  (benchmark/panel stats byte-identical).
- `docs/kb/stress-episode-replay.md` — meta-policy section documents
  both commands, the violation/warning rules, verification evidence.
- `docs/ssot/jobs/trading/2026-12-25-stress-oracle-bound-contract.yml`
  — decision/infra trail.

## Verification (venv pandas 3.1.2 / numpy 2.5.5, lab data tier)

- `oracle-bound` on sector-mom12 daily ledger (carries `regime_up`
  column, spans 2007→2026): **PASS**, exit 0 — all 6 episodes `ok`,
  regime_flips counted (bear-2022: 11, set-2014-coup: 7,
  set-2024-25-political: 11; covid windows flat → 0 flips, matching
  the regime6m-gate baseline finding). 3 warnings = honest null
  bench_corr pearson on flat books.
- `oracle-bound` on MAI ledger (no regime column): **FAIL**, exit 1 —
  per-episode `regime_flips is null` violations on all 5 covered
  episodes. The contract bites exactly where intended.
- `check-oracle-bound` on the pass artifact: ok, 1 map checked.
- Doctored artifact (bear-2022 deleted): violation pinpointed at
  `$.policies.sector-mom12-regime.episodes: missing per-episode
  breakdown for 'bear-2022'`.
- `check-oracle-bound` on stress-episodes.json itself: correctly
  reports "no per-episode breakdown found".
- Regression: `replay` subcommand and `stress_section()` import
  (score_wave1 path) unchanged and working.

## Delegation note

The oracle bound artifact itself is OPS-2712 phase-3 deliverable on
`trading-meta-policy-chess-layer` (backlog; needs phase-0 sleeve tapes
+ phase-1 regime classifier + phase-2 switching rules first). What this
card owed the suite spec — that the bound MUST include the per-episode
breakdown — is now a hard, checkable contract rather than a comment;
the phase-3 card already carries the contract note in comms, and the
catalog/KB name the exact commands to produce and validate the
artifact.

## spec_coverage

- item: "meta-policy oracle bound (OPS-2712 phase 3) must include per-episode breakdown"
  status: done
  note: contract is now executable — oracle-bound emits meta-policy-oracle-stress/v1 with policies.<name>.episodes{} for every catalog id; check-oracle-bound enforces presence + regime_flips non-null (verified fail on regime-less tape, pass on regime-carrying tape); catalog meta_policy_contract + KB doc name the commands; the bound computation itself is delegated to OPS-2712 phase 3 (trading-meta-policy-chess-layer, backlog)

## Follow-ups / notes

- Phase-3 implementer runbook: build combined sleeve NAV tape WITH a
  `regime`/`regime_label`/`regime_up` column → `oracle-bound --tape
  oracle-bound=<nav.csv>` → commit artifact under
  `docs/reports/trading-strategy-eval/`; `check-oracle-bound` can gate
  it in review.
- Foreign artifact shapes are accepted by the checker (recursive
  episode-id-keyed map discovery), so a phase-3 artifact that embeds
  the breakdown under any reasonable key still validates.

lessons:
- Spec-gap "contract" items can be closed by making the requirement executable (producer + validator subcommands) when the consuming phase is still backlog — prose contracts get forgotten, exit-code contracts don't.
- This host has no uv/pandas in system python (PEP 668); `python3 -m venv /tmp/x && pip install pandas numpy` is the reliable dispatch-host pattern for the trading-eval scripts.
- Recursive "find dicts keyed by episode ids" validation accepts foreign artifact shapes without a schema negotiation — cheaper than pinning the phase-3 output format before it exists.
- build-catalog stats are deterministic — regenerating stress-episodes.json after a contract-block change produces a contract-only diff (verified).
