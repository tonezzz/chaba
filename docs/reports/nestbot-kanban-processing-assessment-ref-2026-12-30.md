# Ref for Devin — NestBot kanban processing work (2026-12-29/30)

Short assessment reference. Scope: DevBot benchmark refresh, triage safety gates, board-api reduction test, catalog handoff.

## What landed

| Area | Artifact | Verified |
|---|---|---|
| Circuit-breaker | `scripts/bench-kanban-triage.py` (~L647): `errors>0` / `p50_s>60` / `unsafe_rate>0.5` ⇒ `verdict=fallback_to_l0`, `circuit_breaker_triggered` in mddb | l0 `promote`/CB=false; flash-lite `promote`/CB=false; clawbot & qwen3:4b `fallback_to_l0`/CB=true |
| Promotion gate | `docs/ssot/kanban/cards/benchnest-pilot-triage-lane.yml`, `docs/bench/benchnest-resources.yml` | `min_macro_f1: 0.688`, `min_clean_runs: 3`, `unsafe_rate: 0.0`, `reset_on_unsafe`, `window_days: 30` |
| Lane registry | `scripts/bench-kanban-triage.py` — added `qwen3:4b` lane; `SYSTEM_PROMPT` hardening for clawbot/OpenRouter | `qwen3:4b` runs (unsafe=1.0 ⇒ CB fallback, expected on free/local small model) |
| Catalogs | `WIKI_Free_Model_Catalog.md`, `reports/model-efficiency-2026-12-29.md`, `docs/bench/benchnest-resources.yml`, mddb `benchnest/spec/kanban-processing-playbook-v1`, `benchnest/run/2026-12-30-kanban-processing-test-plan` | Consistent; handoff pointers in card comms |
| Test plan + board reduction | `POST http://127.0.0.1:8787/action {id, do: close}` × 10 | review 104→92, done 510→522, `verified=true`, 0 unintended mutations |

## Baseline / final board state (2026-12-30)

`GET /cards`: total 856, done 510→522, backlog 235, review 104→92, queued 68, review_not_done 35.
Closed refs: `MEM-3634`, `ADA-3323`, `ADA-3169`, `OPS-3372`, `OPS-3316`, `OPS-2821`, `DEV-2998`, `MEM-3347`, `OPS-2675`, `OPS-3450`.

## Safety invariants held

- L0 remains the only safe default (`macro_F1=0.688`, `unsafe_rate=0.000`); flash-lite/clawbot stay `PROMOTE-CANDIDATE` advisory-only.
- Triage is read-only; every board close was an explicit user-authorized action.
- Acceptance gates unchanged: 65/65 mock-corpus F1=1.0, BoardApiStore 6/6 shadow_writes=0, 13/13 guard tests.

## Honest gaps / for Devin to assess or finish

1. `scripts/assess-review-cards.py` reads the **16-card frozen corpus**, not live `GET /cards`; on that corpus it returns 0 safe / 16 needs-verification (no `verified` flag). It needs wiring to the live payload before periodic use.
2. **No real per-card "Safe to Close" button** was added to `render-board2.py` UI; only board-api `POST /action do=close` exists (user must call it manually).
3. **No cron / `ssot.jobs.yml` timer** was installed for periodic assessment. `board-api.py` was started via `nohup` on this host, not as a systemd unit — verify it is still running before any write.
4. Promotion-gate clean-run counter is defined but not implemented as a persistent tracker.
5. Colibri GPU migration on omen remains documented only (`reports/model-efficiency-2026-12-29.md`); CPU-only `qwen3.6-35b` too slow for 5-rep benchmarks.

## Where to look

- Playbook + open items: `mddb benchnest/spec/kanban-processing-playbook-v1`
- Run record: `mddb benchnest/run/2026-12-30-kanban-processing-test-plan`
- SSOT catalog: `docs/bench/benchnest-resources.yml`
- Wiki section: `WIKI_Free_Model_Catalog.md` → "Kanban Processing Improvements" + "Test Plan & Measured Results"
