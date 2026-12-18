# Dispatch outcome — nesttools-phase-4b-ada-voice-lane-consum-9e2458

## What was done

Made the ada-voice lane consume the generated tool-surface artifacts
(`docs/ssot/generated/tool-surfaces/ada-voice/tools.d.manifest.yml`)
instead of relying on hand-synced `backend/tools.d/manifest.yml` rows.

The fix target is the **ada-voice repo**, so the change lives on a
dispatch branch in a worktree nested inside this dispatch worktree:

- Repo: `ada-voice` (github.com/tonezzz/ada-voice)
- Branch: `dispatch/20261219-nesttools-phase4b-ada-voice` (local only —
  NOT pushed, NOT merged, per dispatch rails)
- Commit: `9cd0254` on top of `origin/main` `6d720f1`
- Worktree path: `./ada-voice-wt/` inside this dispatch worktree
  (registered via `git worktree add` against `~/CascadeProjects/ada-voice`)

### Implementation (backend/tools_loader.py)

Chose the **runtime overlay** adoption path (spec allowed "merge
generated rows at build/deploy time, or a sync script"):

- `load()` now merges the generated fragment's `tools:` rows over
  `manifest.yml` per-name: generated keys win on collision,
  manifest-only keys (`enabled: false`, `daily_cap_usd`, hand extras)
  survive, and manifest names absent from the registry stay legal —
  hand-edits remain legal everywhere during transition, no marker
  surgery needed.
- `ADA_TOOL_SURFACES_MANIFEST` env overrides the fragment path (default
  `~/CascadeProjects/chaba/docs/ssot/generated/tool-surfaces/ada-voice/
  tools.d.manifest.yml`, same convention as `ADA_CHANNEL_DECLS_YML`);
  `off` disables. Explicit non-default `tools_dir` (tests) opts out
  unless the env var is set. No chaba checkout → no overlay.
- `registry()` mtime cache now covers manifest + fragment.

### Merge order decision (declared_not_live staged drops)

Decided: **overlay-first, module-presence-gated.** Generated-only rows
whose module file is absent (`asset_save`, `kk_places`, `wp_read`,
`wp_update`) skip at info level instead of logging a load error, and
auto-activate when their module ships — zero manifest edits needed
later. Rows present in both manifest and fragment keep the existing
error-on-missing-module behavior.

`realtime_provider.decls.yml` stays a drift/coverage baseline by design
(the generator itself says full schemas stay inline) — this change
consumes the manifest surface; decl-schema adoption is a separate,
larger decision. Channel decls were already consumed
(`nesttools-channel-aware-decls`).

## Chaba-side deliverables (this worktree, committed d6ce3f76d30)

- `docs/kb/agent-tool-federation.md` — phase-4 section gained the
  2026-12-19 ada-voice adoption note.
- `docs/ssot/jobs/mcp-tools/2026-12-19-nesttools-phase4b-ada-voice-lane.yml`
  — full job trail (design, staged-drop order, verification, remaining).

## Verification

- `python -m unittest tests.test_tools_loader` in ada-voice-wt: **19
  tests OK**, incl. 5 new `GeneratedOverlayTest` cases (add /
  override+preserve / staged-drop skip / off / manifest-only).
- Live load smoke on mn01 with the real generated fragment: 36 tools,
  0 errors, overlay on == off (staged drops correctly pending modules).
- `scripts/tool-lint.py`: clean (68 pre-existing warnings).
- Chaba `--check` drift gate unaffected — it diffs the live manifest
  FILE; this is a runtime merge, not a file sync.

## How to verify / next steps

1. Review/merge `dispatch/20261219-nesttools-phase4b-ada-voice` into
   ada-voice `main` (push was not done per dispatch rails).
2. Deploy per ada-voice AGENTS.md: staging verify on idc02, then
   `deploy-ada.sh` on idc03. First load log should show the info-level
   skip lines for the 4 staged drops.
3. When `asset_save`/`kk_places`/`wp_read`/`wp_update` modules ship,
   they activate with no further wiring.
4. ada-ocb lane (opencode.json mcp block + ada_mcp.py bridge) remains
   unconsumed — separate card.

lessons:
- The card lives in chaba kanban but the fix target is the ada-voice repo — a `git worktree add` of `~/CascadeProjects/ada-voice` nested inside the dispatch worktree keeps everything in-scope while giving a real `dispatch/*` branch.
- `tools_loader.load(tools_dir)` is the test seam: gating the generated overlay on "explicit non-default tools_dir opts out unless ADA_TOOL_SURFACES_MANIFEST is set" keeps every existing temp-dir test deterministic.
- `registry()` caches on manifest mtime only — any new config input (here the generated fragment) must join the mtime key or updates never reload.
- "Merge under markers" wasn't needed: per-key merge (generated wins, manifest-only keys survive) keeps hand-edits like `enabled: false` legal without marker surgery, and leaves the chaba `--check` live-FILE drift gate untouched.
- Declared_not_live staged drops are best handled module-presence-gated at load (info skip) rather than merged into manifest.yml — they self-activate when the module lands and never pollute reg.errors.
