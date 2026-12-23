# Dispatch outcome — nesttools-ada-voice-drop-promotion (ADA-1906)

## Result: DONE — Drop 24 promoted, deployed, live-verified

The staged phase-2 thin adapter (`integrations/ada-voice/opencode/ada_mcp.py`,
2627 lines, 30 FastMCP tools) is now live as the ada-control bridge on idc02.

### What changed

**ada-voice repo** (tonezzz/ada-voice):
- PR #31, squash-merged to `main` as `c6bb041` — branch
  `dispatch/25691206-180424-adaocb-thin-adapter`.
- `opencode/ada_mcp.py` replaced verbatim with the staged chaba drop
  (sha256-identical, verified before commit).
- 5 bridge test files rewritten for the thin-client architecture
  (`_board_get` door stubs replacing removed local-resolution mocks);
  `verify_board_reads.py` repointed at `/board/*` doors.
- Fixed a pre-existing date-bombed test
  (`test_devin_read_action_daily_today_count_job_id_prefix` hardcoded
  `20261205-` job-id prefixes while computing "today" dynamically —
  failed on main from 2026-12-06 onward; unrelated to this drop but it
  blocked the deploy-gate suite).
- Gates: `pytest tests/ -q` → 2076 passed / 5 skipped;
  `scripts/tool-lint.py` → clean.

**Deploy:** `ada-ocb-bridge-sync.service` on idc02 fast-forwarded
`~/CascadeProjects/ada-bridge` `71056803 -> c6bb041d` (triggered manually
post-merge; the 15-min timer would have caught it anyway). `opencode.json`
needed no change — all 30 tool names/arg shapes stable.

**Live verification (idc02, bridge @ git-c6bb041):**
- `scripts/ocb-eval.py --bridge ~/CascadeProjects/ada-bridge/opencode/ada_mcp.py
  --mode tools` → **10/10 PASS**, benchmark doc
  `ada-ha-scenario-reports/benchmark/ocb-eval-20261206-182605`. Covers
  `/board/resolve`, `/board/context`, `/board/attention`, `/board/next`,
  `/board/pick`, `/board/preflight` — zero reimplemented board logic.
- Real `opencode run --standalone` session: `ada_status(ADA-1837)`
  answered correctly from live board-api; `ada_card_action(BEN-1897,
  do=hold)` exercised the two-call confirmed gate end-to-end
  (`ok:true, verified:true`; mutation confirmed via `/board/resolve`).
  BEN-1897 is the designated throwaway parity-probe card ("safe to
  mutate/archive").

**chaba repo (this worktree):**
- `integrations/ada-voice/README.md` — Drop 24 ledger entry + section
  marked DEPLOYED with merge sha, sync result, and live-verification
  details.
- `ssot.tools.yml` unchanged — tool count (30) and surfaces identical;
  phase-2 inventory notes already landed under OPS-1890.

### How to verify

- `ssh idc02 'cd ~/CascadeProjects/ada-voice && .venv/bin/python
  scripts/ocb-eval.py --bridge ~/CascadeProjects/ada-bridge/opencode/ada_mcp.py'`
  → expect 10/10.
- `ssh idc02 'git -C ~/CascadeProjects/ada-bridge log --oneline -1'` →
  `c6bb041`.
- Card comms on `nesttools-ada-voice-drop-promotion` carry the same trail.

### Notes / leftovers

- tony-dell's live `~/CascadeProjects/ada-voice` checkout is DIRTY on
  branch `ada-consult-pr12-edit` (uncommitted `opencode/ada_mcp.py` +
  test edits) — deliberately untouched; the worktree carried the merge.
  Whoever owns that branch should rebase over `c6bb041`.
- BEN-1897 now carries `action.status: idle` from the hold smoke —
  inconsequential on a throwaway bench card.
- `ada-control` MCP server in *this* dispatch session could not list
  tools (expected — it targets a different bridge config); live proof
  was done on idc02 per the card spec.

lessons:
- ada-voice repo forbids merge commits (`gh pr merge --merge` fails) — use `--squash`; dispatch branches still land as squash commits on main.
- tony-dell's `~/CascadeProjects/ada-voice` can be dirty/on a feature branch — always check `git status`/`branch` before assuming it's the edit point; a `git worktree add` from `origin/main` is the safe path for dispatch drops.
- The real FastMCP `@mcp.tool` decorator injects a top-level `bridge` envelope key into every tool result — tests asserting `doc == payload` must strip it (`_strip_bridge` helper added in the rewritten tests).
- Selection tokens are minted for EVERY `/board/next` + `/board/pick` candidate, keyed by `ref or id` — candidates without a ref still get a token under their id.
- ada-voice suite has date-bombed tests (hardcoded `YYYYMMDD` job-id prefixes vs real `datetime.now`) — run the full suite before merging, not just touched files.
