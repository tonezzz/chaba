# Dispatch outcome — nesttools-gmail-gdrive-door-for-non-ada-bb4c2c (attempt 2: merge resolution)

Card: federate Gmail + Google Drive access for non-Ada lanes through the
NestTools registry / doc-archive door on idc03:11025.

This session was the **conflict-resolution dispatch** spawned after
attempt 1 (`dispatch/25691215-184641-...`) pushed 2 commits that
merge-sweep could not land: `docs/ssot/infrastructure/ssot.mcp-wrappers.yml`
conflicted with master's nesttools-phase-4 commit `37703a0a983`. Tony
answered the merge-conflict request with "resolve — let devin resolve
the conflict and land it".

## What changed (this session)

No new feature work — the stranded branch already contained the full
implementation (see `dispatch-outcome-25691215-184641-...md` for the
complete inventory). This session:

1. Merged `origin/dispatch/25691215-184641-current-state-verified-2026-12`
   into `dispatch/25691215-195812-current-state-verified-2026-12`
   (based on origin/master `de57b75`).
2. Resolved the single conflict in `ssot.mcp-wrappers.yml`: both sides
   had appended allowlist rows at EOF — master added
   `allowlist-mcp-health`/`allowlist-icloud`/`allowlist-ha-michael`,
   the branch had backfilled those same 3 rows verbatim plus its own
   `allowlist-doc-archive` + `allowlist-doc-archive-readonly`. Resolution
   = union (master's rows + branch's 2 new rows); the branch's copies of
   the 3 shared rows were byte-identical so nothing was lost.
   Master's `status: legacy` flips on the mcp-health/icloud ssh wrappers
   merged cleanly (branch never touched those hunks).
3. Regenerated `docs/ssot/generated/tool-surfaces/devin/mcpServers.tony_dell.json`
   — the pre-commit drift gate caught that attempt 1 had only regenerated
   the tony_omen artifact; tony_dell now carries the same
   `doc-archive` entry (`disabled: true`, pending activation).
4. Merged latest `origin/master` (`124c96af`, +31 commits: board-api card
   churn, vault-sync, focus-inbox) into the branch — zero file overlap
   with the work set, clean merge, so merge-sweep's final merge is
   trivial.

## Result

- `git diff origin/master HEAD` = exactly the 23 intended work files.
- `python3 scripts/gen-tool-surfaces.py --check` (full, live surfaces
  via ssh): **0 failures**, 14 warnings — all expected
  `declared_not_live` for the staged `ada_drive_*`/`ada_gmail_*` bridge
  tools + 4 pre-existing manifest warnings (asset_save, kk_places,
  wp_read, wp_update — same on master).
- `--check --repo-only`: 0 failures.
- `pytest tests/board/test_runner_tooling_contract.py`: 15 passed
  (devin-dispatch.sh SHADOW edit sha256 pin verified against merged file).
- `stacks/idc01/doc-archive`: 15 tests passed (fastapi+pillow venv).
- All pre-commit gates green on both merge commits (fast tests,
  ansible-lint, tool-surfaces drift both hosts, SSOT validation,
  ssot-optimize).

Commits on `dispatch/25691215-195812-current-state-verified-2026-12`:
- `0dbde0d4a11` merge of stranded 184641 branch (conflict resolved)
- `464b6c4c518` merge of origin/master@124c96af

## How to verify

- `git diff origin/master...HEAD --stat` → only the card's work files.
- `python3 scripts/gen-tool-surfaces.py --check` → 0 failures.
- `grep -n "allowlist-doc-archive" docs/ssot/infrastructure/ssot.mcp-wrappers.yml` → 2 rows.
- After merge-sweep lands + follow-through deploys (unchanged from
  attempt 1): `curl -H 'X-API-Key: …' http://100.102.134.91:11025/v1/gmail/profile`.

## Not done (unchanged — needs deploy/approval, out of dispatch scope)

Same 5 items as attempt 1: idc03 doc-archive redeploy + GMAIL_TOKEN_FILE,
doc-archive-door.env provisioning on agent-lane hosts,
deploy-mcp-scripts.yml + generate-mcp-config.py + registry staged→active,
ada-voice merge of Drop 27, Gmail OAuth consent-screen publish.

lessons:
- Append-at-EOF registry conflicts resolve as union — but verify the "shared" rows are byte-identical before dropping one side's copy (here they were).
- gen-tool-surfaces has per-host artifacts (mcpServers.<host>.json for BOTH tony_omen and tony_dell) — regenerating only one host fails the pre-commit drift gate on the other; run `--host` for each or the default all-hosts pass.
- Dispatch branches go stale fast (kanban-commit every ~15min + board-api churn) — merging origin/master into your branch before close-out makes merge-sweep's final merge trivial; check `comm -12` on the two changed-file lists first.
- The "Compaction summary" auto-commit can carry real worktree changes under a misleading message — diff it before assuming it's a pure artifact.
