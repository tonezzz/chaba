# Dispatch outcome — nesttools-telemetry-schedule-emit-devin-00af50

Card: `nesttools-telemetry-schedule-emit-devin-00af50` (ref DEV-2061,
follow-up to `nesttools-telemetry-standard`, feeds OPS-1925 dead-tools).

## What changed

Commit on `dispatch/20261208-211406-follow-up-to-nesttools-telemet`
(worktree, not pushed):

- `scripts/nesttools/tool-events.py` — two new emitters:
  - `emit-ada --lane <lane> --dir <call-logs>`: pairs
    `function_call`/`function_result` lines in
    `~/.local/share/ada/call-logs/<day>-<session>.jsonl` into canonical
    `tool_call` events. Real `latency_ms` = result.ts − call.ts;
    `ok:false`/error-field results → `failed_status`; calls unpaired
    >30min → `interrupted`, younger deferred; orphan results still
    emit. Positional `~i` event_id suffix handles sessions that reuse
    a call id (synthetic leak-t/dead-t sessions reuse "ms-1").
  - `emit-ada-ocb --dir <audit-dir>`: converts
    `~/.local/share/ada-control/calls.jsonl` lines (self-contained:
    ts/tool/elapsed_s/ok|error) into events; `latency_ms` =
    elapsed_s×1000; `event_id` = sha1(raw line) so replays and
    `calls.jsonl.*` rotations dedupe; payloads never copied.
- `docs/ssot/infrastructure/ssot.jobs.yml` — 14 new hourly jobs
  (`every: 1h`, `condition_path`-gated on the data source, `emit_run`):
  - `tool-events-emit-devin` ×7 devin hosts (con01, tony_omen,
    tony_dell, idc02, idc03, mn01, macbook)
  - `tool-events-emit-ada` ×2 (idc03 lane=ada-voice, tony-omen
    lane=ada-dev)
  - `tool-events-emit-ada-ocb` ×5 (idc02, tony-dell, idc03, tony-omen,
    mn01 — mn01 added beyond parity OCB_LOG_HOSTS; it has a live
    calls.jsonl)
- Regenerated `systemd/generated/<host>/` (28 unit files) and
  `docs/ssot/generated/jobs.*.yml`.
- `docs/kb/nesttools-tool-call-telemetry-standard.md` — emitter table
  statuses + scheduling section.
- `tests/ops/test_tool_events_emit.py` — 10 tests.
- `docs/ssot/jobs/devnest/2026-12-08-nesttools-telemetry-emit-schedule.yml`
  — job trail.

## Result

Items (1)–(3) of the spec are implemented and verified. Item (4)
(agy/opencode instrumentation) is genuinely separate runtime work —
carded as OPS-2119 via board-api.

**Premise correction:** the card asked to "add ts/latency_ms at write
time in ada-voice", but call-logs already carry `ts` + `session_id` on
every line — a chaba-side post-hoc emitter yields *real* latency
(result.ts − call.ts) without touching the ada-voice repo (whose edit
point is tony-dell + deploy-ada.sh anyway).

## How verified

- `pytest tests/ops/test_tool_events_emit.py` — 10/10 pass
  (pairing, latency, ok/error mapping, interrupted grace, orphan
  results, duplicate-id suffixes, idempotent rerun, payload scrub).
- Real-data smoke: 2 real idc03 call-log files → 12 events (8 ok,
  4 failed_status, latencies 0–43s); 200-line idc02 calls.jsonl tail →
  161 events; `census --days 30` aggregates both lanes cleanly.
- `emit-devin` live on con01: +983 events (8614→9597 sink), rerun
  idempotent; ~8s on the 483MB sessions.db.
- `render-jobs.py --check` OK (449 jobs); `jobs-render-drift.py
  --repo-only` 1 ok / 0 warn / 0 fail.

## Deployment note

Units are **declared, not yet installed** — by design. Post-merge,
`chaba-repo-sync` refreshes each exec checkout and the daily
`jobs-units-converge` converge-check auto-installs the committed
`systemd/generated/` manifests fleet-wide. First scheduled runs
backfill ~14 days of ada call-logs per host (emit-ada `--days`
window) and full sessions.db history per devin host (emit-devin
first-run backfill, deduped on event_id).

## Known gaps (documented in the job trail)

- agy/opencode: no call log exists → OPS-2119.
- ada lane attribution is per-directory, not per-instance (idc03 mixes
  tony/michael/guest; tony-omen mixes ada-dev+ada-kk-dev) — same
  limitation as the parity census.
- emit-ada history depth = `--days` window (14d default); deeper
  backfill is a manual `--days N` run.
- devin `latency_ms` stays null / `ts` stays session-floor
  (sessions.db has no per-call clock — documented standard floor).

lessons:
  - ada call-logs already carried ts+session_id — verify the premise
    before planning a cross-repo write; the post-hoc emitter beat the
    card's write-time ask (real latency_ms).
  - Synthetic test sessions (leak-t/dead-t) reuse call id "ms-1" —
    pair call/result positionally + suffix event_id ~i or counts
    silently collapse.
  - jobs-units-converge.yml auto-installs committed
    systemd/generated manifests via daily converge-check — declaring
    in ssot.jobs.yml + regenerating IS the deployment path.
  - parity-scorecard DEVIN_HOSTS says "tony-macbook" but the
    ssot.jobs.yml host key and ansible jobs_host are "macbook";
    ssh name is tony-macbook.
  - `emit-devin`'s `skipped_existing: len(have & seen)` is always 0
    (seen only holds new ids) — new emitters count it properly.
