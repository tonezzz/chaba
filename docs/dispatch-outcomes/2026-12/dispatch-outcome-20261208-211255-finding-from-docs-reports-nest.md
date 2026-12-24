# Dispatch outcome — nesttools-devin-dispatch-door (SEC-1914)

## What changed / was found

**Finding: the audit verdict was stale — the voice `devin` dispatch
spawn already terminates at board-api.** Verified against ada-voice
`origin/main` (8983e8e): `devin action=dispatch` calls
`devin_dispatch._board_dispatch` → `board_client.post("/card", …)` with
`action={type:dispatch, repo}`, `queue:true`, `on_exists:queue`,
`from:ada` — board-api validates `action.repo` against the dispatch
whitelist + executor/lane contract (`scripts/board/board-api.py` ~L3086)
and kanban-dispatch claims the card. Live since ada-voice `f38ea04`
(2026-11-09), ~4 weeks before the 2026-12-06 audit scored the row
lane-only off the `backend:` registry string.

Residual lane-only surface — documented **accepted-risk** with
compensating controls named (the card's allowed alternative):

- `action=followup` — ssh `devin-dispatch followup` on tony-dell injects
  a message into an *existing* task only (`no task <id>` fails closed);
  cannot spawn sessions or pick a repo. Controls: DEVIN_CONFIRMED_TOOLS
  confirmed=true + 120s confirm_token enforced server-side in
  tool_runner; `devin` ∈ SECONDARY_BLOCKED_TOOLS (non-owner voices
  blocked entirely); ADA_READ_ONLY kill switch; change-request event
  logging.
- `action=answer` — writes `answer/<task_id>` to the mddb
  devin-handoff bank directly (mddb-write leg already carded under
  `nesttools-door-mddb-writes`) + same followup path.
- Playbook dispatch (`devin_dispatch.dispatch playbook=`) still ssh's
  `devin-dispatch start` directly, but is **unreachable from the voice
  surface** — the `devin` decl is `additionalProperties:false` with no
  playbook/params and `DevinMixin.devin()` never passes them. Noted:
  if ever re-exposed it must route through the board first.

## Deliverables (commit `16fffb33e7e` on `dispatch/20261208-211255-finding-from-docs-reports-nest`)

- `docs/ssot/infrastructure/ssot.tools.yml` — `dev.dispatch` `backend:`
  corrected to the real split (board-api /card spawn + devin-dispatch
  ssh/ledger for followup|answer); notes extended with SEC-1914
  verification + accepted-risk rationale + playbook caveat.
- `docs/reports/nesttools-write-door-audit-2026-12-06.md` — verdict row
  annotated + dated post-audit correction addendum.
- `docs/ssot/jobs/board/2026-12-08-nesttools-devin-dispatch-door.yml` —
  trail doc with per-action door/accepted-risk status.

No ada-voice change needed; no new follow-up card filed (the generic
mddb-write door decision is already `nesttools-door-mddb-writes`).

## How to verify

- `grep -n "_board_dispatch\|board_client.post" ~/CascadeProjects/ada-voice/backend/devin_dispatch.py`
- `grep -n "additionalProperties" ~/CascadeProjects/ada-voice/backend/realtime_provider.py` (devin decl ~L2650)
- `sed -n '3086,3089p' scripts/board/board-api.py` (repo whitelist)
- `git show 16fffb33e7e --stat`

lessons:
- Write-door audit rows keyed off the ssot.tools.yml `backend:` string can be stale — always trace to the ada-voice source (`backend/tool_runner/devin.py` → `backend/devin_dispatch.py`) before scoring lane-only; f38ea04 had already door-routed the spawn a month before the audit.
- The voice `devin` tool's playbook path is dead code from the voice surface: decl `additionalProperties:false` + `DevinMixin.devin()` never passes playbook/params — check reachability before treating a bypass path as live.
- ssot.tools.yml plain-scalar `notes:` fields reject `: ` (colon+space) anywhere in continuation lines — PyYAML ScannerError; use `—` instead.
