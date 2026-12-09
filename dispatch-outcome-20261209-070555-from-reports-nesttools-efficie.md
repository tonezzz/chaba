# Dispatch outcome — agent-meta-tools-collapse (OPS-2054)

## What changed

Commit `e8178eb3233` on `dispatch/20261209-070555-from-reports-nesttools-efficie` (6 files, +268/-59):

- `docs/ssot/infrastructure/ssot.tools.yml` — new canonical row
  `agent.info` (kind:tool, `sig: action,knob,value,person,voice,key,resolution`,
  req action, policy mixed, mutates, transport `native-decl + stdio-mcp`,
  agents ada-voice/ada-dev/ada-ocb, all surfaces -> `ada_info`). The five
  absorbed rows (`agent.persona`, `agent.resolve_action`, `agent.self_test`,
  `agent.self_verify`, `agent.bridge_info`) gained `alias_of: agent.info`;
  their surfaces/agents/sig are retained as the alias map but emit nothing.
- `scripts/gen-tool-surfaces.py` — new `is_alias_row()`/`ada_alias_map()`;
  all emitters skip `alias_of` rows (ocb_tool_rows also gained the missing
  `status: disabled` skip — no live rows affected); `drift_check` accepts
  live alias surface names as `alias (transition)` warnings instead of
  `live_undeclared` failures; `realtime_provider.decls.yml` gains an
  `aliases:` block and `ada-control.tools.json` an `aliases` object.
- `docs/ssot/generated/tool-surfaces/*` — regenerated for tony_omen +
  tony_dell: `ada_info` added to decl stubs, all 4 channel-decls lists,
  and the ocb bridge tool list; `ada_persona`/`ada_resolve_action` and the
  three `ada_self_*`/`ada_bridge_info` names removed from emitted surfaces.
- `docs/ssot/jobs/mcp-tools/2026-12-09-agent-meta-tools-collapse.yml` —
  job trail (design, verification, token delta, follow-ups).

## Result / verification

- `python3 scripts/gen-tool-surfaces.py --check` (canonical idc03 ada-voice
  over ssh): **0 failures**, 12 warnings — all expected transition entries
  (`ada_info` declared_not_live on both surfaces until ada-voice adopts;
  5 alias warnings). This satisfies "--check clean".
- Decl-token delta (live decl dicts evaluated with real
  `voice_config.GEMINI_VOICES`, JSON chars/4 ≈ tokens, same convention as
  the nesttools dead-tools job):
  - voice: `ada_persona` 1691c + `ada_resolve_action` 455c = 2146c (~536
    tok) → projected `ada_info` 1588c (~397 tok) = **~−140 tok per voice
    session**; channel-decls net −1 name/channel.
  - ocb: 3 zero-arg bridge tools → 1 `ada_info(action=…)`, est. ~−150–250
    tok on the opencode lane.
- `pytest tests/ada/test_tools_commands_catalog.py`: 5/5 pass.
- `ssot-validate-all.mjs`: 2 pre-existing YAML errors in unrelated job
  files (not touched by this change).

## Follow-up

- Card **ADA-2139** filed (backlog): implement `ada_info` decl +
  `_ALIASES` entries in ada-voice `realtime_provider.py`, single
  `ada_info` FastMCP tool + aliases in `opencode/ada_mcp.py`, deploy via
  `deploy-ada.sh`. Until then the drift gate reports `ada_info`
  declared_not_live — by design. After adoption, remove the five
  `alias_of` rows.

## Prior failure note

The 4 earlier attempts all died at opencode-lane staging (`exit=2
INVALIDARGUMENT`) before doing any work — a lane/infrastructure failure,
not a task failure. This run (executor=devin) did the work directly.

lessons:
- gen-tool-surfaces.py `--check` drift gate compares generated decl names against the LIVE ada-voice checkout (idc03 via ssh) — registry-only collapses need an alias mechanism (`alias_of:` rows → transition warnings) or --check fails on live_undeclared.
- `ocb_tool_rows` in gen-tool-surfaces.py was missing the `status: disabled` skip the other emitters have — fixed while adding alias skips; watch for similar asymmetries when extending emitters.
- Multi-line plain YAML scalars break on any ": " inside continuation lines (e.g. `alias_of: agent.info`) — use `=` or quote in job-file subtitle/notes.
- ssh to idc03 works from idc02 dispatch worktrees, so `--check`'s canonical-host drift path is usable unattended; local `~/.config/devin/mcp_config.json` does NOT exist on idc02 (devin drift leg skips with a warning).
