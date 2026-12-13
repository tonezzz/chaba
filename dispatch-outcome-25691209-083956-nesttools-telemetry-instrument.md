# Dispatch outcome — nesttools-telemetry-agy-opencode-instrumentation

Card: `nesttools-telemetry-agy-opencode-instrumentation` (OPS-2119), spec
item 4 of `nesttools-telemetry-schedule-emit-devin-00af50`. Branch
`dispatch/25691209-083956-nesttools-telemetry-instrument`, commit
`3807e0fc99b` (not pushed, per dispatch rules).

## What changed

- **`scripts/nesttools/tool-events.py`** — new `emit-opencode`
  subcommand. Reads `~/.local/share/opencode/opencode.db` (`mode=ro`)
  and exports canonical `tool_call` events for BOTH schemas the fleet's
  opencode versions write: v1 `part` rows (`data.type=="tool"`,
  `tool`/`callID`/`state.{status,time.{start,end},error}`) and v2
  `session_message` `type='assistant'` rows whose `data.content[]`
  holds `{type:"tool", id, name, state:{...}, time:{created,ran,
  completed}}`. `latency_ms` is real (end−start / completed−ran);
  `permission.*`/deny-signature → `denied`, other errors →
  `failed_status`; non-final statuses younger than `--grace-s` (2h)
  defer, older emit `interrupted`; `--days 30` bounds the scan.
  Payloads (`state.input`/`output`) are never copied into events.
- **`ansible/files/antigravity/agy-readonly/server.py`** — agy has no
  post-hoc call log at all (conversation `steps` are protobuf blobs;
  transcripts record only user/system steps), so the fleet-owned
  read-only MCP server now appends one canonical event per `tools/call`
  (real `latency_ms`, `ok` from `isError`, lane `agy`, per-process
  session id, best-effort — telemetry failure can't break MCP). Covers
  the board/ssot/mddb surfaces it owns; agy builtin tools and remote
  docs-chaba/context7 servers are NOT captured (documented caveat).
  Deploys via `deploy-nesttools-surfaces.yml` converge — not deployed
  by this dispatch.
- **`docs/ssot/infrastructure/ssot.jobs.yml`** — declared
  `tool-events-emit-opencode` (`every: 1h`, `condition_path` on
  opencode.db) on all 7 `opencode_hosts`: con01, tony_omen, tony_dell,
  idc02, idc03, mn01, macbook. Regenerated `systemd/generated/<host>/`
  units (`render-jobs.py`) and `docs/ssot/generated/jobs.<host>.yml`
  catalogs (`render-jobs-catalog.py`); `jobs-render-drift.py
  --repo-only` clean. The idc03 `devin-session-mining` unit diff is
  unrelated upstream manifest drift picked up by the re-render.
- **`docs/kb/nesttools-tool-call-telemetry-standard.md`** — emitters
  table, `emit-opencode`/agy sections, runbook commands, scheduling
  paragraph updated; agy/opencode no longer listed as a gap.
- **`tests/ops/test_tool_events_emit.py`** — 5 new `EmitOpencode`
  tests (both-schema emit+latency, denied/failed mapping, running
  defer→interrupted, migrated duplicate call-id dedupe, missing db).
  15/15 pass.
- **`docs/ssot/jobs/devnest/2026-12-09-nesttools-telemetry-agy-opencode.yml`**
  — job trail with findings, coverage caveats, verification, lessons.

## Verification

- `pytest tests/ops/test_tool_events_emit.py` — 15 passed.
- Live emit on tony-dell: 1236 tool-part rows scanned → **964 unique
  events** into `~/var/chaba/reports/tool-calls.jsonl` in <1s; rerun
  fully idempotent. The 272 "missing" rows were the same calls stored
  in both v1 and migrated-v2 tables with identical call ids —
  `event_id` dedupe correctly collapsed them (pinned by a unit test).
- agy server stdio smoke: initialize + `ssot_grep` + unknown-tool call
  → 2 canonical events (ok / failed_status) with real latency, no
  args leaked; `ast.parse` clean (matches playbook `validate: ast`).
- `python3 scripts/render-jobs.py --check` OK (461 jobs, 8 hosts);
  `jobs-render-drift.py --repo-only` 1 ok / 0 fail.

## Follow-ups (documented, not done)

- parity-scorecard `ALL_LANES` doesn't list `opencode`/`antigravity` —
  utilization rows for these lanes are a consumer-side follow-up; the
  census already aggregates any lane string in the sink.
- Jack IDE's disposable opencode home
  (`~/.local/share/jack-ide/opencode-home`) is a separate store — no
  job declared for it.
- Full agy coverage (builtin tools, docs-chaba/context7) needs an
  agy-side hook that doesn't exist today.

lessons:
- opencode.db is NOT one schema — v1 `part` and v2
  `session_message.content[]` coexist on upgraded hosts, and migrated
  sessions duplicate calls with identical call ids; exporters must read
  both and dedupe on the call id.
- agy leaves no usable post-hoc trace (protobuf step blobs,
  user-only transcripts) — when a runtime can't be wrapped, instrument
  the fleet-owned MCP server it calls and document the coverage
  boundary.
- jobs-render-drift.py --repo-only checks BOTH systemd/generated units
  AND docs/ssot/generated/jobs.<host>.yml catalogs — run render-jobs.py
  AND render-jobs-catalog.py after editing ssot.jobs.yml.
- A "no call log" lane can still be covered if it calls a
  fleet-owned MCP server — the server process IS the recording
  surface (per-process session id is the documented floor).
