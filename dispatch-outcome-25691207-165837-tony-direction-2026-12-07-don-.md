# dispatch outcome — nesttools-channel-aware-decls

## What changed (chaba worktree, commit 8e86cd12329)

- `docs/ssot/infrastructure/ssot.tools.yml` — new `vocab.channels`
  (voice / telegram / line / web; absent `channels:` = every channel)
  and `channels: [voice]` on `audio.voice_fx` + `avatar.facial_expression`.
  Borderline keeps documented in-row: `speaker.enroll` (who='guest'
  name-binding needs no audio — guest webchat depends on it),
  `speaker.profiles` (list/remove/alias text-safe), `media.percussion`
  (drives the sonify page's own audio surface).
- `scripts/gen-tool-surfaces.py` — `row_channels()` validation,
  `ada_channel_decls()` per-channel exposed-name sets, new artifact
  `ada-voice/channel-decls.yml`, `channels:` emitted on decl stubs.
  `--check` artifact-freshness gate covers the new file automatically.
- `docs/ssot/generated/tool-surfaces/ada-voice/channel-decls.yml` —
  voice: 77 decls; telegram/line/web: 75 each.
- `docs/ssot/jobs/mcp-tools/2026-12-07-nesttools-channel-aware-decls.yml`
  — job SSOT: classification rationale, measurement, and the ready-to-apply
  `ada_voice_patch_spec` for realtime_provider.py.
- `docs/ssot/generated/tool-surfaces/devin/mcpServers.tony_omen.json` —
  regenerated; pre-existing artifact drift (wrapper_path() absolutizes
  script args only when the file exists in ~/.config/devin/mcp-scripts
  on the generating host — host-dependent output, worth a follow-up).

## Result

- Text channels carry measurably fewer decls: -2 decls
  ({set_facial_expression, voice_fx}), ~226 est. tokens saved per text
  session (AST-scanned real decl dict sizes, ~chars/4). Voice unchanged.
- The delta is small because text lanes are full assistant lanes — only
  two decls are truly dead without session audio/avatar. The value is
  the axis: future voice-only tools are one `channels:` line.
- realtime_provider filter itself is ada-voice repo code — out of scope
  for this chaba dispatch (ada-voice checkout on tony-dell is another
  session's dirty feature branch). Delivered as patch spec in the job
  yml + spawned follow-up card **ADA-2064** (repo ada-voice, dispatch).
  OpenRouterTextProvider inherits the filter free via its
  _session_config probe.

## How to verify

- `python3 scripts/gen-tool-surfaces.py` then
  `python3 scripts/gen-tool-surfaces.py --check` — artifact drift 0 for
  the new file (live-surface FAILs vs the stale local ada-voice checkout
  are pre-existing/environmental).
- `grep -A3 "voice:" docs/ssot/generated/tool-surfaces/ada-voice/channel-decls.yml`
  vs `telegram:` — diff is exactly {set_facial_expression, voice_fx}.
- After ADA-2064 lands: `_session_config` decl diff voice vs telegram.

lessons:
- gen-tool-surfaces wrapper_path() resolves ~/.config/devin/mcp-scripts
  args to absolute paths only when the file exists locally — generated
  devin artifacts are host-dependent; committed drift reappears per host.
- speaker.enroll looks voice-only but who='guest' name-binding needs no
  audio — guest webchat (channel=web) depends on it; check per-action
  audio dependence before marking a multi-action decl voice-only.
- Board-api /card + /comment hit "write lock saturated" under
  kanban-commit races — retry with ~30s backoff, it clears.
- ssot job-yml: scalar key followed by a `- ` list is invalid YAML —
  use `key: |` block scalars for bullet prose under artifacts:/findings:.
