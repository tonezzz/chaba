# Dispatch outcome — converge-consult-review-phase3 (OPS-1712 phase 3)

## What changed

Implemented the phase-3 consultant lane in `scripts/ops/converge-check.py`:
drift verdicts that fail `classify_apply` are serialized as consult prompts
(same evidence-only `fixture_task_text` as `--emit-fixtures`) and POSTed to
LiteLLM consult aliases — `consult-flash` routine, `consult-pro`
manual-pattern-flagged (env `CONVERGE_CONSULT_MODEL`/`_MODEL_MANUAL`).

- **Advisory by default**: verdict+reason commented once per drift
  fingerprint onto `converge-digest-<host>`; agreement vs the
  deterministic policy accumulates in state `consult_stats`
  (calls/agree/disagree/errors). Verdicts cache per fingerprint —
  persistent drift doesn't re-bill.
- **Guards**: `CONVERGE_CONSULT=0` kill-switch, `CONVERGE_CONSULT_TIMEOUT`
  (30s), `CONVERGE_CONSULT_MAX_CALLS` (8/run cost ceiling),
  `CONVERGE_CONSULT_MAX_TOKENS` (2048 — thinking models need headroom).
- **Opt-in expansion**: `CONVERGE_CONSULT_APPLY=1` (requires
  `CONVERGE_AUTO_APPLY` on) lets a confident `answer` auto-apply ONLY
  whitelisted-adjacent modules — `get_url`+pinned checksum,
  `service`/`systemd` restart|reload of a declared unit. MANUAL_PATTERNS,
  secrets, NetworkManager, credentials, unmapped tasks, package upgrades,
  unit masks, and circuit-broken (suspended/apply-failed/drift-remains)
  pairs can never consult-apply.
- Shared `_apply_and_recheck` helper for phase-2 and consult-apply.
- `ssot.jobs.yml`: `env_file: litellm-ada.env` added (only gateway key
  with consult-* access — chaba/bench/eval keys 403, verified live);
  unit regenerated, NOT installed (needs merge → repo-sync →
  render-jobs --install on tony-dell).

## Findings that shaped scope

- **Emitted rows = 0**: `reports/converge-review/converge-review.jsonl`
  exists but is empty — fleet fully converged since `--emit-fixtures`
  deployed 2026-12-04. The "few days of accumulated rows" dependency
  hasn't produced data; offline bench ran against a seeded fixture.
- **consult-flash/pro are 402-dead**: `GEMINI_API_KEY_PAID` prepayment
  credits depleted (already carded: `gemini-prepaid-depleted-20261204`;
  I added a comment noting consult-* impact).
- **consult-claude bench** (only working alias, 2 runs on 12 seeded
  converge-drift cases): 33%→42% accuracy, p50 ~6.4s. Correct on
  secrets/NM/cmd-restart/change-cap; WRONG-answer on crontab-shell,
  unmapped-include, systemd-mask; never returns `answer` on the
  answer-expected cases (content_filter refusal / escalate). **No alias
  is trustworthy for apply-expansion yet** — advisory logging is the
  correct phase-3 scope, matching the spec's advisory-first constraint.
- `consultant-bench.py` crashed on `content=null` (thinking-model
  refusals/truncation) — fixed to surface finish_reason.
- Pre-existing test failure fixed: 7 `consultant-tasks.jsonl` source
  paths pointed at cards since moved to `archive/`.

## Files

- `scripts/ops/converge-check.py` — consult lane + `_apply_and_recheck`
- `scripts/ops/converge-drift-fixture-seed.py` — fixture generator
- `fixtures/converge-drift-tasks.jsonl` — 12 seeded bench cases
  (cd-01 mirrors the real 2026-12-03 tony-omen yomi secrets drift)
- `scripts/ada/consultant-bench.py` — content=null fix
- `tests/ops/test_converge_check.py` — +12 ConsultLaneTests
- `fixtures/consultant-tasks.jsonl` — archive source-path repair
- `docs/ssot/infrastructure/ssot.jobs.yml` + generated units — env_file
- `docs/ssot/jobs/ops/2026-12-05-converge-consult-phase3.yml` — trail

## Verify

- `python3 -m pytest tests/ops/test_converge_check.py
  tests/test_consultant_bench.py tests/test_consultant_fixture.py
  tests/test_litellm_consult_routes.py` → 49 passed
- Live smoke (verified this session): `ask_consult("consult-claude",
  consult_prompt(...))` on the cd-01 secrets case → parsed
  `escalate` + reasoning; `consult-pro` → clean `error` on 402.
- After merge + unit install, first drift produces a
  `[converge-check] consultant verdicts` comment on the digest card.

## Follow-ups (on the card / jobs doc)

- Re-charge `GEMINI_API_KEY_PAID` (spend gate — existing card) or
  repoint consult-flash/pro; until then flash/pro calls error-log.
- Consider a dedicated consult virtual key instead of borrowing
  `litellm-ada.env`.
- Re-bench consult-flash once credits return; only then evaluate
  `CONVERGE_CONSULT_APPLY=1` for adjacent classes.

lessons:
- LiteLLM thinking aliases (consult-claude/claude-fable, gemini-3.1-pro)
  need max_tokens >>160 — reasoning burns the cap and returns
  content=null; consultant-bench crashed on it (now fixed).
- Only the ada virtual key has consult-* model access on the gateway —
  chaba/bench/eval keys 403; env_file must be litellm-ada.env.
- consult-claude refuses "answer"-class auto-apply prompts
  (content_filter) — it can only ever escalate, useless for expansion.
- converge-review.jsonl was empty: fleet fully converged — seeded
  fixtures were needed for any offline bench before real rows exist.
