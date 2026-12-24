# Dispatch outcome — opencode-lane-promotion-decision (2026-12-15)

## What was done

Decision-card analysis for `opencode-lane-promotion-decision`
(OPS-2339): quantify the last 30 days of devin dispatch sessions by
shape (read-only/report vs branch-code) to price options A/B/C.

## Method

Parsed every `started devin-task-… (dispatch executor=… profile=…)` and
`ran under executor=…` comms line across `docs/ssot/kanban/cards/**`
for 2026-11-15..2026-12-15 — 1,762 dispatch starts. Shape classified by
explicit profile/task_class plus slug-prefix patterns for
investigation/report dispatches; spot-checked samples to bound the
heuristic error.

## Findings

- Executor mix (30d): devin 1,257 starts (71%), opencode 364 (21%),
  claude 114, kk_mac_local 16, jules 11. ~40 devin starts/day.
- Read-only/report-shaped share of devin sessions: **~15–25%**
  (point ~20%, ≈230–315 sessions/30d). ~800+ are unambiguous
  code/config; ~137 are trading-lab artifact/code sessions.
- Cost context: ~3.5M tokens/devin-session fleet average → devin
  dispatch ≈ ~4.4B tokens/month; the RO share ≈ ~0.8–1.1B tok/mo
  avoidable (RO sessions skew cheaper).
- Key structural finding: opencode lane **S5 branch_code requires
  STRONG_MODELS** (claude-fable/gemini-3-pro/gpt-5.2-codex,
  $2–50/M tokens) + independent verifier — full promotion does NOT make
  the ~70% code volume free. Only S3 (read_only+report, free/local
  models) is genuinely free. Lane is currently at S0 after the
  2026-12-14 evidence reset (OPS-2102).

## Deliverables

- Analysis doc (committed on this branch):
  `docs/ssot/jobs/devnest/2026-12-15-opencode-lane-promotion-decision-analysis.yml`
- Decision-ready comment posted to the card with per-option
  cost/evidence.
- Board request raised: `opencode-lane-promotion-path-pick-the-di-f2265d`
  — options A (full promotion) / B (accept devin + optimize) /
  C (hybrid S3-only) ★, suggested **C**.

## How to verify

- Card comms on `opencode-lane-promotion-decision` (analysis comment +
  open request).
- Reproduce counts: grep `started devin-task` / `executor=` in
  `docs/ssot/kanban/cards/**` comms within the window.
- Stage/model constraints: `scripts/devnest/lane_gate.py` STAGES +
  STRONG_MODELS.

## Notes

- Awaiting Tony's answer on the raised request; card stays in review
  until answered (request blocks auto-close).

lessons:
- Dispatch-start events are recoverable fleet-wide from card comms
  (`started devin-task-… (dispatch executor=…)`) — no MDDB/host access
  needed for executor+shape stats.
- Slug prefixes like `context-`/`found-`/`decision-` describe card
  provenance, not session shape — roughly a third of slug-matched
  "read-only" dispatches turn out to be code fixes; always spot-check.
- lane_gate STAGES: only S3 (read_only+report) runs free models; S5
  branch_code mandates paid STRONG_MODELS — "promote the lane" ≠ "make
  code free".
