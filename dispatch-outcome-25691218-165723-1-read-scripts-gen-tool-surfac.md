# dispatch outcome — gen-tool-surfaces-check-opencode-serve-config

Card: `gen-tool-surfaces-check-opencode-serve-config` (OPS-2591 follow-up).
Host: tony-dell worktree `dispatch-wt-25691218-165723-1-read-scripts-gen-tool-surfac`.
Commit: `f197101b1bc` — feat(nesttools): drift-gate opencode-serve mcp surface per host.

## Decision: option (a) — second generated/checked surface, NOT consolidation

Verified on idc02 that the two files are different layers of opencode's
config merge, not duplicates of one surface:

- `~/.config/opencode/opencode.json` is the **global base** every opencode
  process loads — `opencode run`/CLI, the OpenChamber-managed serve
  (pid env `OPENCODE_CONFIG=~/.config/openchamber/run/instances/*/
  opencode.managed.json`, which carries only plugins/skills/permissions),
  and `opencode serve` :4096 via its OPENCODE_CONFIG override. It holds
  the MCP set OpenChamber sessions actually spawn (ada-control,
  mcp-debug, mcp-weaviate, mcp-health, mddb, context7 — confirmed via
  process tree: managed serve pid 1092953 parents all of them).
- `~/.config/opencode-serve/opencode.json` is the **OPENCODE_CONFIG
  override** only `opencode-serve.service` (:4096) loads — curated
  `providers.litellm` picker map (deliberate subset maintained by
  sync-opencode-models.py `serve_pass`), `model` pin, `permission`, and
  the allowlist-wrapped `mcp.playlive` entry.

Symlinking either direction breaks consumers: global→serve loses
ada-control & co. from the base layer (OpenChamber bridge dies); serve→
global forces the picker curation/`permission: {*: allow}`/model pin onto
every opencode process and collides with the full route map
sync-opencode-models maintains for devnest lanes. Provider sets, MCP sets,
and schema roles (`provider`+`$schema`+`agent`+`skills` vs
`providers`+`model`+`permission`) genuinely differ — the card's own
fallback condition. Fleet survey: idc02 is the ONLY host whose serve
config has an `mcp` block (idc03/tony-omen/con01/tony-dell serve configs
have `mcp: []`; mn01 has no serve config).

## What changed

- `docs/ssot/infrastructure/ssot.tools.yml` — `mcp.playlive` gains an
  `opencode_serve:` spec (`hosts: [idc02]`, `server_key: playlive`,
  verbatim entry incl. `environment`, `timeout_ms: 120000`). Still
  deliberately not an `opencode:` row (canonical artifact models
  ada-voice's repo `opencode/opencode.json`; host-absolute commands don't
  belong there). Notes updated.
- `scripts/gen-tool-surfaces.py` —
  - `opencode_serve_mcp_blocks(reg)`: provider rows' `opencode_serve:`
    specs → `{host: {server_key: entry}}`; remaining keys pass through
    verbatim, `timeout_ms`→`timeout` (same convention as `opencode:`).
  - Emits `ada-ocb/opencode-serve.mcp.<host>.json` per declared host
    (new committed artifact `ada-ocb/opencode-serve.mcp.idc02.json`).
  - `--check` diffs each committed serve artifact's `mcp` block against
    the host's live `~/.config/opencode-serve/opencode.json` over ssh
    (BatchMode, `_`→`-` host map), same drift classes as the canonical
    check (live_undeclared / declared_not_live / entry mismatch, `_redact`
    normalization). `--repo-only` skips live reads; unreachable host =
    warning, matching fleet-unreachable-is-not-missing policy.
  - New `--opencode-serve-config HOST=PATH` (repeatable; bare PATH applies
    to all declared hosts) for local drift tests.
- Docs — `docs/kb/agent-tool-federation.md` (model diagram + phase-3
  artifact/drift-gate lists), `ssot.mcp.yml` playlive note (now points at
  the `opencode_serve:` declaration + records why the two files are not
  consolidated), `ssot.jobs.yml` tool-surfaces-drift-check note.

## Verify

- `python3 scripts/gen-tool-surfaces.py --check --host tony_omen` and
  `--host tony_dell`: **0 failures**; new check line
  `ada-ocb.opencode-serve.idc02: live=['playlive'] generated=['playlive']`.
  The scheduled weekly job on idc03 picks this up automatically —
  idc03→idc02 ssh verified (`cat` returns the playlive mcp key).
- `--check --repo-only` both hosts: 0 failures (artifact freshness covers
  the new file in CI/pre-commit).
- Deliberate drift tests all caught:
  - hand-edit committed artifact (`enabled: false`) →
    `FAIL artifact drift: ada-ocb/opencode-serve.mcp.idc02.json`;
  - drifted live copy via `--opencode-serve-config idc02=...` →
    `entry mismatch` (enabled flip) + `live_undeclared server: rogue-server`;
  - emptied mcp block → `declared_not_live server: playlive`.

## Notes / caveats

- The card brief said the gate "diffs the legacy ~/.config/opencode/
  opencode.json" — it actually diffs ada-voice's repo
  `opencode/opencode.json`; the host-global config is observed (server
  names only) by mcp-inventory/mcp-fleet, already covered by the
  suppressed `mcp-idc02-undeclared-configured` finding. The genuinely
  uncovered surface was the serve config — now gated.
- No live host files were modified; this is registry+generator+docs only.
- Pre-commit ssot-optimize gate passed (2 baseline-covered warnings).

lessons:
- ssot.mcp.yml / ssot.jobs.yml `notes:`/`note:` fields are SINGLE-QUOTED YAML scalars — a literal `'` (e.g. "host's") breaks parsing; double it (`''`) like the surrounding text does.
- In gen-tool-surfaces.py emit_all, loop vars leak — naming a loop `host` shadowed the devin-lane host param and silently emitted mcpServers.idc02.json; use distinct names (serve_host) near the `host` param.
- opencode merges ~/.config/opencode/opencode.json (global base) with $OPENCODE_CONFIG per process — OpenChamber managed instances prove it (their managed.json has no mcp yet sessions spawn the global mcp servers). "Which opencode.json" has three real answers on idc02: repo project config, global base, serve override.
- `opencode debug config` does NOT list the OPENCODE_CONFIG file as a source — verify config layering via /proc/<serve-pid>/environ + child-process tree instead.
