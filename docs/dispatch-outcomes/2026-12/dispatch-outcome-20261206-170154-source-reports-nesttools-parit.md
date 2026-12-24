# Dispatch outcome — nesttools-parity-registry-drift (OPS-1898)

## Result

DONE — rerun of `python3 scripts/nesttools/parity-scorecard.py run`
shows **zero uncarded declared_not_live / live_undeclared gaps**.
Coverage after remediation: ada-voice 100% (74/74), ada-voice-guest
100% (9/9), ada-ocb 100% (29/29), devin 100% (22/22); ada-dev
probe_failed (known outage, carded separately as
ada-dev-lane-down-since-1127 — its gaps are now suppressed by design
since a dead lane is an outage, not drift). Remaining report gaps are
33 fixture_no_surface (expected lane/domain absences) + 1 parity_fail
(memory-search MDDB timeout — already carded
ada-memory-search-mddb-timeout).

## What changed

**Registry (`docs/ssot/infrastructure/ssot.tools.yml`, 118 -> 127 rows):**
- 4 stale WP-writer rows (cms.wp_post/cpt_post/place_report/chat_page)
  consolidated into one `cms.wp` row — the writers merged into the `wp`
  tool 2026-11-24; old names survive only as `_ALIASES`.
- +11 backfilled rows for live-but-undeclared surfaces:
  board.inbox (NEW canonical row for focus-inbox writes — the catalog
  gap; board-api POST /inbox door, agents:[] since no lane has a packaged
  surface), board.envelope_draft/stage (ada-ocb), wiki.read, wiki.search,
  media.map_embed, sys.gesture_controls, sys.printer, agent.capabilities,
  agent.consult (ada-dev only per manifest instances), ops.fleet_jobs,
  comms.hotmail_mail.
- memory.asset_save + places.lookup marked `status: staged` (staged
  drops never deployed — verified absent on idc03).
- host.status: removed ada-ocb + devin agents (ocb wrapper is staged
  drop 19 never deployed; devin reaches via CLI/HTTP door, not an mcp
  surface — board.kanban precedent). Surfaces now ada-voice/ada-dev.
- devin key aliases: mcp.ha_mn_ha_dev surface `mn-ha-dev+michael-dev`
  (macbook key = same mn01:9585 backend); mcp.colab_upstream surface
  `colab-mcp+colab` (macbook `colab` = same uvx upstream).
- inventory header + gaps updated.

**`docs/ssot/infrastructure/ssot.mcp.yml`:** key-alias notes for
mn-ha-dev (macbook `michael-dev`) and colab-mcp (macbook `colab`).

**`evals/nesttools-parity/fixtures.yml`:** inbox-write canonical
`[]` -> `[board.inbox]`; new `accepted_gaps:` mechanism (empty — every
gap was remediated, none needed accepting).

**`scripts/nesttools/parity-scorecard.py`:**
- `probe_ada_builtin_decls()` — unions realtime_provider builtin decl
  names into ada-voice/ada-dev live sets (set_facial_expression is a
  real decl invisible to /api/tools; mirrors mcp-inventory's
  ada_voice_names AST approach).
- `_ADA_RUNNER_INTERNAL` — subtracts confirm-gate plumbing
  (pending_confirm/confirmation_audit/policy_identity) that leaks into
  /api/tools via dir(tool_runner) but is not an agent tool.
- `probe_ada_ocb()` — adds `ada_control` self-surface when an ocb host's
  opencode.json enables the bridge (mirrors mcp-inventory
  observed.add("ada_control")).
- coverage excludes non-active row statuses (disabled/staged/etc.) from
  the denominator.
- build_gaps skips probe_failed lanes (dead lane = outage, not drift).
- accepted_gaps matching + `uncarded_gaps` count + Accepted gaps section.
- bugfix: OUT_DIR.mkdir before .partial.json cache write (fresh-checkout
  crash).

**Host change (explicit card instruction):** removed retired `mcp-focus`
server from tony-macbook `~/.config/devin/mcp_config.json` (backup
`mcp_config.json.bak-20261206` on host).

**Job doc:** `docs/ssot/jobs/mcp-tools/2026-12-06-nesttools-parity-registry-drift.yml`

## How to verify

```
python3 scripts/nesttools/parity-scorecard.py coverage
# -> ada-voice 100% (74/74), ada-ocb 100% (29/29), devin 100% (22/22),
#    guest 100%, gaps: 0
python3 scripts/nesttools/parity-scorecard.py run   # full: + parity + util
```
Report lands in `reports/nesttools-parity/<date>.{json,md}` (gitignored).
JSON `coverage.lanes.*.missing_declared` / `live_unmapped` are empty for
all reachable lanes; `gaps` contains no declared_not_live/live_undeclared
entries.

## Notes / follow-ups (not this card)

- ada-dev lane still down (card ada-dev-lane-down-since-1127).
- memory.search MDDB timeout persists (card ada-memory-search-mddb-timeout).
- Staged drops asset_save/kk_places/host_status(ocb) still need deploy
  promotion; rows flip live when they land.
- mcp-focus removal was macbook-only; ssot.mcp.yml already marked it
  retired — other hosts never had it.

lessons:
- /api/tools on ada-voice = dir(tool_runner) + tools.d registry — it is NOT the model-declared surface; native realtime_provider decls (e.g. set_facial_expression) and runner plumbing (pending_confirm etc.) both distort it. Union builtin decls (mcp-inventory.ada_voice_names approach) and subtract verified plumbing.
- tools.d manifest `instances: [ada-dev]` gates a tool to the dev lane — check it before giving a new row both agents.
- ssot host keys use underscores (tony_omen) but tailnet ssh names use hyphens — parity-scorecard already maps via host.replace("_","-"); don't "fix" DEVIN_HOSTS.
- YAML plain scalars in ssot.tools.yml break on ': ' inside values (e.g. "pose: wave") — use — or quote.
- Probe-narrative strings like live_status must keep the "ok"/"ok (...)" prefix contract or lane_ok flips to probe_failed.
