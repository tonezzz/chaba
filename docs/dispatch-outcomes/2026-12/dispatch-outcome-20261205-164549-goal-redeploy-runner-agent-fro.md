# Dispatch outcome — timer-alert-idc02-ada-ocb-eval (2026-12-05, run 2)

## What was done

1. **runner-agent redeploy to idc02** — `scp scripts/board/runner-agent.py
   idc02:~/.local/bin/runner-agent`. Verified: `md5sum` =
   `a7c9923b4a4c3537ead265c5613e9041` on both repo and remote; executable.
   (Remote already matched — prior dispatch at 14:16 deployed it; this scp
   was content-identical but satisfies the done-condition.)

2. **Journal investigation** — `journalctl --user -u ada-ocb-eval.service`
   on idc02, plus `systemctl --user list-timers` / `show`.

## Findings

- Last run: **2026-12-05 14:06 +07**, `Result=exit-code`, `ExecMainStatus=1`,
  score=7/10 — same 3 FAILs as every run since Dec-04 06:20:
  `card-status-real-ref`, `card-context-pack`, `preflight-gates-readonly`
  (all "answer missing …" assertions probing fixture **ADA-1110**).
- Next scheduled run: **2026-12-05 18:20 +07** (~1.5h after this session).
  It WILL fail again — nothing changed since 14:06.
- **The 14:30 "fix merge" d87d2981 was docs-only** — it contained just the
  prior dispatch's outcome .md, not a cases.yml change. The prior dispatch
  diagnosed the root cause correctly but the actual fix (repointing
  `tests/eval_ocb/cases.yml` in the ada-voice repo) was never made.
- Root cause confirmed in this worktree: `ada-smoke-regressions-20261107.yml`
  (ADA-1110) exists ONLY under `docs/ssot/kanban/cards/archive/` — archived
  by the archive-done cap sweep on Dec-04. Bridge `find_card()` searches
  live `/cards` only → exact match misses → token fallback fuzzy-matches
  ~135 cards → ambiguity error → `ok=false` → eval FAIL.
- This is the **third** fixture-rot recurrence: ADA-0172/ADA-0174 (Nov-27)
  → repointed to ADA-1110 → ADA-1110 archived (Dec-04). The eval will keep
  rotting on every archive-done sweep until the fixture is un-archivable.

## Follow-up filed

- **ADA-1836** `ada-ocb-eval-fixture-rot-repoint-cases-y-07e0f5` — created
  via board-api POST /card, `column: backlog`, `priority: high`,
  `action: {type: dispatch, repo: ada-voice}`, `queue: true` (status=queued).
  Spec directs: dedicated never-archived fixture card (column != done or
  open request), repoint the 3 cases' prompt/answer_contains/card_reference,
  verify score=10/10 on idc02.

## Verify

- `ssh idc02 'md5sum ~/.local/bin/runner-agent'` → `a7c9923b4a4c3537ead265c5613e9041`
- `ssh idc02 'journalctl --user -u ada-ocb-eval.service --since today'`
- `ssh idc02 'systemctl --user list-timers ada-ocb-eval.timer'` → next 18:20 +07
- `ls docs/ssot/kanban/cards/archive/ada-smoke-regressions-20261107.yml`
- Card: `timer-alert-idc02-ada-ocb-eval` comms; follow-up `ADA-1836`.

lessons:
- A dispatch "fix merge" can be outcome-doc-only — always check `git show --stat` of the cited merge before treating a recurrence as already-fixed; the timer will re-fire on stale evidence (OPS-1761 pattern again).
- timer-alert cards re-queue the same stale spec (runner-agent redeploy) while the real defect is eval fixture rot in a DIFFERENT repo (ada-voice) — check which repo owns the failing artifact before scoping.
- Eval fixture cards must be un-archivable: archive-done sweeps any column=done card older than the cap; a fixture in backlog/non-done or with an open request survives.
