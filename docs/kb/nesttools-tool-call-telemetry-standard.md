# NestTools tool-call telemetry standard

Card: `nesttools-telemetry-standard` (ref OPS-2007, feeds OPS-1925
dead-tools pruning). Status: v1 — devin lane emitting, census reads it.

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
| devin | `tool-events.py emit-devin` | `~/.local/share/devin/cli/sessions.db` `tool_call_state` | **live v1** |
| ada-voice / ada-dev | todo | call-logs `function_call`/`function_result` pairs already carry name+ok; add `ts`/`latency_ms` at write time in ada-voice | gap |
| ada-ocb | todo | `calls.jsonl` on ocb hosts | gap |
| agy / opencode | todo | no call log wired yet | gap |

`emit-devin` derives `ok`/`error_type` from the ACP update: status
`completed` + `terminal_exit.exit_code == 0` → ok; nonzero exit →
`nonzero_exit`; status `failed` → `failed_status`; missing update →
`interrupted`. `latency_ms` is `null` (sessions.db stores no per-call
timing); `ts` is the session `last_activity_at` — a floor, flagged in
the census output.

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

# aggregate the sink (local file or remote hosts)
python3 scripts/nesttools/tool-events.py census --days 14 \
    --hosts con01,tony_omen,idc03

# scorecard utilization now prefers standard events for devin
python3 scripts/nesttools/parity-scorecard.py utilization --lanes devin
```
