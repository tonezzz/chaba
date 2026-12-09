# NestTools tool-call telemetry standard

Card: `nesttools-telemetry-standard` (ref OPS-2007, feeds OPS-1925
dead-tools pruning). Status: v1 — devin + ada-voice/ada-dev + ada-ocb
lanes emitting on hourly timers; census reads them.

## Why

Utilization is currently *grepped* out of per-lane private logs
(ada call-logs `function_call`/`function_result`, ada-control
`calls.jsonl`, devin `sessions.db tool_call_state`). Each lane has a
different schema, no latency, inconsistent ok/error signals, and the
census has to SSH into every host and re-parse. The dead-tools report
(OPS-1925) needs per-tool calls / failures / latency / error-type
numbers — this standard makes that a measurement, not a log scrape.

Reference conventions adopted:

- **nyx-builds/mcp-audit** — per-tool rollups: calls, latency, error
  rate; alert rules on error-rate thresholds.
- **threadwire/mcp-telemetry** — OTel GenAI `gen_ai.client.tool_call`
  span naming; **secret scrubbing**: events carry tool *names* and
  status only, never args, results, or payloads.
- **autotel** — lane attribution on every event.

## Event schema (one JSON object per line, JSONL)

```json
{"v": 1, "event": "tool_call", "event_id": "<lane>:<call_id>",
 "lane": "devin", "host": "con01", "session": "<session-id>",
 "tool": "exec", "ts": "2026-12-07T16:40:00+07:00",
 "latency_ms": null, "ok": true, "error_type": null}
```

| field | type | required | notes |
|---|---|---|---|
| `v` | int | yes | schema version, currently `1` |
| `event` | string | yes | always `"tool_call"` |
| `event_id` | string | yes | idempotency key `<lane>:<host>:<session>:<call_id>` — replays dedupe |
| `lane` | string | yes | lane name as in the parity catalog (`devin`, `ada-voice`, `ada-ocb`, `agy`, …) |
| `host` | string | yes | emitting host shortname |
| `session` | string | yes | lane session identifier (devin: sessions.db id) |
| `tool` | string | yes | canonical tool name — devin: `_meta.cognition.ai/inferenceToolName` falling back to ACP `kind`; ada lanes: declared tool name |
| `ts` | string | yes | ISO-8601 with offset; **approximation allowed** — devin has no per-call clock, uses session `last_activity_at` (documented floor) |
| `latency_ms` | int\|null | yes (nullable) | wall time of the call; `null` when the lane does not record it |
| `ok` | bool | yes | `true` iff the call completed without error |
| `error_type` | string\|null | yes (nullable) | coarse class, not a message: `nonzero_exit`, `failed_status`, `timeout`, `denied`, `interrupted`, `unknown` |

**Never emit**: arguments, command text, results, file contents,
tokens, or any payload — names + status only (threadwire scrubbing
rule). `event_id` must be stable across re-exports so sinks can dedupe.

## Sink

v1 sink is an **append-only JSONL file per host**:

```
~/var/chaba/reports/tool-calls.jsonl      # CHABA_TOOL_CALLS_LOG overrides
```

Same contract as `~/var/chaba/reports/timeline.jsonl` / `job-runs.jsonl`
(`scripts/lib/report.py`): producers append, consumers read across
hosts over SSH. A lane emits by appending canonical events — either
live (in-process hook) or via a post-hoc exporter for lanes whose
runtime can't be modified (devin CLI).

v2 options already sanctioned by the card: mirror into an MDDB
collection (`chaba-tool-calls`) or POST batches to board-api. Until
then the JSONL files ARE the shared sink — the census aggregates them.

## Emitters (per lane)

| lane | emitter | source | status |
|---|---|---|---|
| devin | `tool-events.py emit-devin` | `~/.local/share/devin/cli/sessions.db` `tool_call_state` | **live** — `tool-events-emit-devin` hourly on all 7 devin hosts |
| ada-voice / ada-dev | `tool-events.py emit-ada --lane <lane>` | `~/.local/share/ada/call-logs/<day>-<session>.jsonl` `function_call`/`function_result` pairs | **live** — `tool-events-emit-ada` hourly on idc03 (ada-voice) + tony-omen (ada-dev) |
| ada-ocb | `tool-events.py emit-ada-ocb` | `~/.local/share/ada-control/calls.jsonl` on bridge hosts | **live** — `tool-events-emit-ada-ocb` hourly on idc02, tony-dell, idc03, tony-omen, mn01 |
| opencode | `tool-events.py emit-opencode` | `~/.local/share/opencode/opencode.db` — v1 `part` rows AND v2 `session_message` assistant `content[]` tool parts (both schemas, deduped on call id) | **live** — `tool-events-emit-opencode` hourly on all 7 opencode hosts |
| agy (antigravity) | in-process, inside `agy-readonly/server.py` | no post-hoc log exists — the fleet-owned read-only MCP server appends one event per `tools/call` | **live** — deploys via `deploy-nesttools-surfaces.yml` (mn01 only; covers board/ssot/mddb surfaces — agy builtin tools and the remote docs-chaba/context7 servers are NOT captured) |

`emit-devin` derives `ok`/`error_type` from the ACP update: status
`completed` + `terminal_exit.exit_code == 0` → ok; nonzero exit →
`nonzero_exit`; status `failed` → `failed_status`; missing update →
`interrupted`. `latency_ms` is `null` (sessions.db stores no per-call
timing); `ts` is the session `last_activity_at` — a floor, flagged in
the census output.

`emit-ada` pairs call/result lines by `id` (positional `~i` suffix on
the event_id when a session reuses an id — synthetic test sessions do)
and gets a **real** `latency_ms` = `result.ts - call.ts` at
second-granularity (call-logs write `timespec="seconds"`). `ok` comes
from the result payload: `ok:false` or an `error`/`errors` field with
no `ok` → `failed_status`; unpaired calls older than `--grace-s`
(30min default) → `interrupted`; younger ones defer to the next run.
Orphan results (call outside `--days` window) still emit with
`latency_ms: null`. Lane covers a whole call-logs dir — idc03's dir is
shared by tony/michael/guest instances and tony-omen's by
ada-dev+ada-kk-dev; per-instance split is a documented follow-up (same
limitation as the parity census).

`emit-ada-ocb` reads self-contained audit lines (`ts`, `tool`,
`elapsed_s` → `latency_ms`, `ok`/`error` → verdict; exceptions map to
`unknown`). `session` is the constant `ocb` — the bridge audit line
carries no session id. `event_id` = `ada-ocb:<host>:ocb:<sha1(raw
line)[:16]>` so replays and `calls.jsonl.*` rotations dedupe. Payload
fields (`args`, `result_preview`) are never copied into events.

`emit-opencode` reads the opencode session store
(`~/.local/share/opencode/opencode.db`, `mode=ro`) which records tool
calls in **two schemas** depending on the installed version: v1 `part`
rows (`data.type=="tool"`, fields `tool`/`callID`/`state.{status,time.
{start,end},error}`) and v2 `session_message` rows
(`type='assistant'`, `data.content[]` items `{type:"tool", id, name,
state:{status,input,error{type,message}}, time:{created,ran,completed}}`,
all ms epochs). Migrated sessions can carry the same call in both
tables with identical call ids — `event_id` dedupe collapses the
overlap (verified on tony-dell 2026-12-09: 1236 rows scanned → 964
unique events). `latency_ms` is real (`end-start` / `completed-ran`,
falling back to `completed-created`); `ok` is `status=="completed"`;
`error` maps `permission.*`/deny-signature → `denied`, else
`failed_status`; non-final statuses (`running`/`pending`) younger than
`--grace-s` (2h default) defer to the next run, older emit
`interrupted`. `--days 30` bounds the scan. `state.input`/`output`
payloads are never copied into events. `session` is the opencode
`ses_*` id; lane is `opencode`.

The **agy** lane has no post-hoc tool-call log at all (conversation
stores are protobuf blobs; transcripts record only user/system
steps), so instrumentation is *in-process*: the fleet-owned
`agy-readonly` MCP server (`ansible/files/antigravity/agy-readonly/
server.py`, deployed to `~/.local/share/agy-readonly/server.py` on
mn01 by `deploy-nesttools-surfaces.yml`) appends one canonical event
per `tools/call` — real `latency_ms`, `ok` from `isError`, lane `agy`.
`session` is a per-process id (`agy-<rand>`): agy spawns one stdio
server per session and MCP exposes no session id, so this is the
closest available identifier — documented floor. **Coverage caveat:**
only the surfaces this server owns (board, ssot, mddb) are captured;
agy builtin tools and the remote `docs-chaba`/`context7` servers bypass
it. Telemetry is best-effort — a sink failure never breaks the MCP
response path.

## Consumers

- `scripts/nesttools/tool-events.py census [--days N] [--hosts ...]`
  aggregates the sink into per-lane/tool `{calls, ok, fails,
  error_types, latency}` — the OPS-1925 dead-tools input.
- `scripts/nesttools/parity-scorecard.py utilization` reads the sink
  for the devin lane when present (falls back to the raw sessions.db
  census otherwise) and reports `standard_events` coverage.
- Alert rules (mcp-audit style): error-rate per tool over a window,
  e.g. `fails/calls > 0.2 && calls >= 10` → dead-tools "called but
  failing" bucket; zero-call rows → prune candidates.

## Running it

```bash
# emit devin-lane events on this host (idempotent — dedupes on event_id)
python3 scripts/nesttools/tool-events.py emit-devin

# emit ada call-log pairs (lane = ada-voice|ada-dev|...; runs on the
# host that owns the call-logs dir)
python3 scripts/nesttools/tool-events.py emit-ada --lane ada-voice \
    --dir ~/.local/share/ada/call-logs --days 14

# emit ada-control bridge audit events (runs on each bridge host)
python3 scripts/nesttools/tool-events.py emit-ada-ocb \
    --dir ~/.local/share/ada-control

# emit opencode session-db tool calls (runs on each opencode host)
python3 scripts/nesttools/tool-events.py emit-opencode \
    --db ~/.local/share/opencode/opencode.db --days 30

# aggregate the sink (local file or remote hosts)
python3 scripts/nesttools/tool-events.py census --days 14 \
    --hosts con01,tony_omen,idc03

# scorecard utilization now prefers standard events for devin
python3 scripts/nesttools/parity-scorecard.py utilization --lanes devin
```

Scheduling (2026-12-08, card
`nesttools-telemetry-schedule-emit-devin-00af50`): `ssot.jobs.yml`
declares `tool-events-emit-devin` on all 7 devin hosts,
`tool-events-emit-ada` on idc03+tony-omen, and
`tool-events-emit-ada-ocb` on the bridge hosts — all `every: 1h`,
`condition_path`-gated on the source existing. Units render into
`systemd/generated/<host>/` and install fleet-wide via
`ansible/playbooks/jobs-units-converge.yml` (daily converge-check
auto-apply).

`tool-events-emit-opencode` (card
`nesttools-telemetry-agy-opencode-instrumentation`, 2026-12-09) runs
the same `every: 1h` pattern on all 7 `opencode_hosts` (con01,
tony_omen, tony_dell, idc02, idc03, mn01, macbook), gated on
`~/.local/share/opencode/opencode.db`. The agy lane needs no emit job —
its events are appended live by the instrumented `agy-readonly` MCP
server (see Emitters table).
