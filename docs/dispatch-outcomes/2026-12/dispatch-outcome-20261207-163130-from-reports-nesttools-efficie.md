# Dispatch outcome — nesttools-telemetry-standard

Card: `nesttools-telemetry-standard` (ref OPS-2007, feeds OPS-1925
dead-tools pruning). Branch: `dispatch/20261207-163130-from-reports-nesttools-efficie`,
commit `93508299adf` (4 files, +594).

## What changed

- **Spec doc** `docs/kb/nesttools-tool-call-telemetry-standard.md` —
  canonical per-call event `{v,event,event_id,lane,host,session,tool,
  ts,latency_ms,ok,error_type}` appended as JSONL to a per-host sink
  (`~/var/chaba/reports/tool-calls.jsonl`, `CHABA_TOOL_CALLS_LOG`
  override; same contract as timeline.jsonl/job-runs.jsonl).
  Secret-scrubbing rule adopted from threadwire/mcp-telemetry: names +
  status only, never args/results/payloads. Per-lane emitter table +
  consumer/alert-rule notes (mcp-audit style error-rate thresholds).
- **Emitter + census** `scripts/nesttools/tool-events.py` —
  `emit-devin` exports `sessions.db tool_call_state` as canonical
  events (idempotent on `event_id`; `ok`/`error_type` from ACP update
  status + `terminal_exit.exit_code` → nonzero_exit/failed_status/
  interrupted/unknown). `census --days N --hosts …` aggregates the sink
  into per-lane/tool calls/ok/fails/error_types/latency avg+p95/
  error_rate — the OPS-1925 input.
- **Consumer** `scripts/nesttools/parity-scorecard.py` — new
  `util_devin_standard()` reads the sink on every DEVIN_HOST over SSH;
  when events exist the devin lane's `by_tool`/`failures` come from
  measured events (`standard` block added), sessions.db census kept as
  fallback.
- **Job trail** `docs/ssot/jobs/devnest/2026-12-07-nesttools-telemetry-standard.yml`.

## Verified

- `emit-devin` on con01: **8614 events** written to the sink; re-run
  dedupes on event_id.
- `tool-events.py census --days 14 --hosts con01`: per-tool stats —
  e.g. exec 6131 calls / 4.4% error rate (nonzero_exit 266),
  read 772 / 5.2%, edit 827 / 5.1%.
- `parity-scorecard.py utilization --lanes devin`: `standard.events`
  = 8614 (con01; other devin hosts 0 until their emitters run),
  `by_tool` now sourced from canonical events.

## Known gaps / follow-ups

- devin `ts` = session `last_activity_at` (no per-call clock in
  sessions.db); `latency_ms` null for this lane — documented floor.
- MCP provider calls still unmetered (ride `mcp_call_tool`) —
  pre-existing gap, unchanged.
- emit-devin is manual per host; ada-voice/ada-ocb/agy emitters not
  built. Follow-ups recorded in the job trail; attempted to file a
  follow-up kanban card via board-api but the write lock stayed
  saturated through retries (see comms).

## How to verify

```bash
python3 scripts/nesttools/tool-events.py emit-devin   # idempotent
python3 scripts/nesttools/tool-events.py census --days 14 --hosts con01
python3 scripts/nesttools/parity-scorecard.py utilization --lanes devin
head ~/var/chaba/reports/tool-calls.jsonl
```

lessons:
- sessions.db tool_call_state has no per-call timestamp or latency —
  join sessions.last_activity_at for ts and emit latency_ms=null;
  source_node_ids is always NULL, don't bother joining message_nodes.
- board-api /card can stay lock-saturated for minutes under
  kanban-commit churn — retry with backoff or record follow-ups in the
  job-trail yml instead of blocking the dispatch.
- parity-scorecard DEVIN_HOSTS uses underscores (tony_omen) for SSH
  targets that need hyphens (tony-omen) — replace('_','-') when shelling out.
