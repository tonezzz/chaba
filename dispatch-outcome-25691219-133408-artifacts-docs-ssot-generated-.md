# Dispatch outcome — nesttools-phase-4c-ada-ocb-lane-consumes-c0514c

## What was done

Made the ada-ocb lane consume the generated tool-surface artifacts
(`docs/ssot/generated/tool-surfaces/ada-ocb/{opencode.mcp.json,
ada-control.tools.json}`) instead of hand-maintained lists. The fix
target is the **ada-voice repo**, so the change lives on a dispatch
branch in a worktree nested inside this dispatch worktree (phase-4b
precedent):

- Repo: `ada-voice` (github.com/tonezzz/ada-voice)
- Branch: `dispatch/20261219-nesttools-phase4c-ada-ocb` (local only —
  NOT pushed, NOT merged, per dispatch rails)
- Commit: `87c367b` on top of `origin/main` `6d720f1`
- Worktree path: `./ada-voice-wt/` inside this dispatch worktree
  (registered via `git worktree add` against `~/CascadeProjects/ada-voice`)

### Implementation

Two consumption paths, matched to each surface's nature:

**(a) `opencode/ada_mcp.py` — runtime tool-list filter.** After all
`@mcp.tool` registrations (including the call-form compat aliases),
`_apply_tool_surface_filter()` loads `ada-control.tools.json` and pops
any registered tool whose name is absent from the baseline's `tools[]`
names + `aliases` keys + `_COMPAT_ALIAS_TOOLS`
(`ada_self_test`/`ada_self_verify`/`ada_bridge_info` — absorbed
agent.info aliases whose registry `alias_of` rows were removed, so the
baseline cannot carry them). Generated names with no implementation
log `declared_not_live` to stderr — same WARN class as the chaba
`--check` drift gate (today: the nine `ada_drive_*`/`ada_gmail_*`
registry rows). Env knobs mirror phase-4b: `ADA_TOOL_SURFACES_OCB`
overrides the artifact path (`off` disables), `ADA_CHABA_CHECKOUT`
overrides the chaba root (default `~/CascadeProjects/chaba`);
missing/unreadable artifact = unfiltered passthrough. Policy gates
(native-menu/two-call, `confirmed`) stay in the bridge — the artifact
is the tool-list baseline only, per spec.

**(b) `opencode/opencode.json` — sync script.** opencode.json is
static JSON the opencode binary reads (no runtime includes), so
`scripts/sync-ocb-opencode-mcp.py` merges the generated
`opencode.mcp.json` `mcp` block into `opencode/opencode.json` —
generated wins the whole `mcp` key, every other key preserved
(indent=2, ensure_ascii, no trailing newline — verified byte-stable
round-trip). `--check` reports drift (added/removed/changed servers)
without writing; same env knobs. Run after registry changes land;
chaba `--check` keeps verifying live == generated.

### Chaba side (this branch)

- `docs/kb/agent-tool-federation.md` — phase-4 adoption note for
  ada-ocb (semantics, env knobs, --check unchanged).
- `docs/ssot/jobs/mcp-tools/2026-12-19-nesttools-phase4c-ada-ocb.yml` —
  job trail.
- `.gitignore` — added `ada-voice-wt/`; also **removed the stray
  `ada-voice-wt` gitlink** that phase-4b's dispatch checkpoint had
  committed (mode 160000 submodule pointer with no .gitmodules — the
  exact sparse-checkout hazard `.dispatch-ada-voice/` was added for).
  `git rm --cached` only; the worktree stays on disk.

## Verification

- `pytest tests/test_opencode_ada_mcp_tool_surfaces.py` — 9 new tests
  OK (filter off/missing/subset/aliases/default-path; sync
  check/drift/write/env-off).
- Full ada-voice suite: **2109 passed, 5 skipped**; `tool-lint.py`
  clean (68 pre-existing warnings).
- Live smoke on tony-dell: importing ada_mcp.py loads the real
  `~/CascadeProjects/chaba` artifact — 31 tools exposed, `hidden=none`,
  `declared_not_live=[9 drive/gmail rows]` on stderr.
- `sync-ocb-opencode-mcp.py --check` vs committed artifact: opencode
  .json mcp block already matches (no drift today).
- `gen-tool-surfaces.py --check --repo-only` (chaba): 0 failures.
- NOT yet verified on idc02/idc03 — needs ada-voice merge + deploy
  (deploy-ada.sh); bridge worktrees pick it up on the next
  ada-ocb-bridge-sync tick after merge.

## How to verify / next steps

- Review: `git -C ada-voice-wt show 87c367b`; chaba commit `9282471`.
- After merge: deploy via `deploy-ada.sh` (idc02 staging first per
  AGENTS.md); the served lanes then load the baseline automatically.
- `ada_drive_*`/`ada_gmail_*` auto-activate through the filter once
  their `@mcp.tool` implementations land — no wiring needed.

lessons:
- Dispatch checkpoint commits can sweep a nested-repo worktree in as a
  gitlink (mode 160000, no .gitmodules) — it breaks sparse-checkout cone
  mode. gitignore the path AND `git rm --cached` any already-tracked
  gitlink; `.dispatch-ada-voice/` exists for exactly this reason.
- FastMCP keeps the whole tool registry in `_tool_manager._tools` —
  popping names there is sufficient to hide tools (call_tool resolves
  through the same dict).
- opencode.json cannot include external JSON — for static-config
  surfaces "consume generated" means a sync script + drift gate, not a
  runtime load; match the mechanism to the consumer (runtime overlay
  for Python-loaded YAML, sync-merge for binary-read JSON).
- Absorbed/compat aliases registered via the `mcp.tool()(fn)` call
  form are invisible to gen-tool-surfaces' AST scan AND to the
  generated baseline — any registry-driven exposure filter needs an
  explicit exempt set for them.
