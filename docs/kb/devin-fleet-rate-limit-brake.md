# Fleet-shared devin rate-limit brake (KNB-2301)

**Status:** proposed (design + PR; needs decision before landing — new board-api endpoint).  
**Card:** `devin-lane-rate-limit-governance` (KNB-2301, review).  
**Builds on:** commit `1f23d5fad26` (family-scoped local brake, per host).

## Problem / evidence

`1f23d5fad26` made the brake family-scoped per host: after a host's own 429 it arms
`families.<family>.until` in `~/.local/share/runner-agent/ratelimit.json` and keeps
non-blocked lanes (opencode/claude/script) claiming. That works on the host that observed
the 429.

It does **not** stop the fleet. Each runner discovers the rate limit independently, so every
runner can start devin-family work until it personally eats a 429. Observed 2026-12-13
(board comm 2026-12-13 18:35, KNB-2301 verify): idc02 ~20 devin starts before arming;
tony-dell 6; mn01 1; con01 7. Fleet-wide 39 rate-limit signatures in the 14:00–18:30 burst.
Done-condition "zero new devin sessions start fleet-wide while the provider is rate-limited"
was not met.

## Current code (read end to end)

- `scripts/board/runner-agent.py`
  - `RATELIMIT_FILE = STATE_DIR / "ratelimit.json"`; `RATELIMIT_COOLDOWN_S` (default 1800).
  - `rate_limit_scan(unit, result)` scans collect tail, then taskdir `stderr.log/events.jsonl/run.json/usage.json/verdict.json`, then journal/log tail for `RATE_LIMIT_PAT`.
  - `ratelimit_record(unit, sig, family="devin")` arms/extends `log.families[family].until = now + cooldown` (best-effort write; never breaks finish path). Also keeps legacy top-level `until` for conservatism.
  - `_rl_family(ex)` maps executor -> family (`""`/`devin` -> `devin`; others keep their name).
  - `ratelimit_blocked()` returns active families; legacy pre-attribution shape returns `{"*"}`.
  - `ratelimit_reason()` returns the global reason string (used by `_capacity_reason` / verdicts).
  - `finish_pass()`: on signature, records `fam = _rl_family(ent.ex)`, posts a comms note naming the held family.
  - `claim_pass()`: if capacity reason is the ratelimit reason, sets `rl_active=True`, clears `cap` so non-blocked lanes proceed, and per-card skips families in `ratelimit_blocked()` with a `note_defer("ratelimit", ...)`.
  - `verdict_pass()`: mirrors claim_pass (reports per-card reason, not "eligible").
- `scripts/board/kanban-dispatch.py` has its own independent global rate-limit brake (`ratelimit_record/reason/scan_task`, local file) — not family-scoped, not fleet-shared. Out of scope for this minimal PR but named here because it is the other devin-lane claim surface.

## Mechanism survey (existing)

| Mechanism | What it is | Fit for fleet brake |
|---|---|---|
| board-api `POST /ready` (`scripts/board/board-api.py` `do_ready`, stores `READY_STATE_DIR/verdicts.json` under `READY_LOCK`) | runner readiness reports (per-host verdicts/active). Off-repo state, no card writes, no render. | Same state-file/lock pattern is reusable; but /ready is POST-only and per-host verdict-shaped. |
| board-api routes | `/action,/card,/comment,/request,/respond,/pipeline,/inbox,/publish,/lesson,/job,/report,/ready,/cards,/card,/queue,...` — no `/ops-event`, no `/metrics`, no `/brake`. | No existing read/write surface for a transient fleet brake. |
| `/publish` (`do_publish`, `scripts/board/publication.py`) | canonical event fan-out to sinks (job/lesson/report/news/telegram/board/json) with outbox+noise policy. | Write fan-out, not a cheap shared read surface runners can poll; heavier than needed. |
| ops-events (`kanban-dispatch.ops_event`, `lesson_qc.ops_event`) | write `kind=ops-event` docs to MDDB `ada-ha-events-*` via mddb-cms POST. | Write-only to MDDB; runners don't read MDDB; adds MDDB dependency/credentials/availability. |
| MDDB | knowledge/events store (mddb-cms). | Not on runner hot path; availability not guaranteed; wrong dependency for an advisory brake. |
| Runner local state | `~/.local/share/runner-agent/ratelimit.json` etc. | Host-local only (the bug). |
| Card field / well-known card | card YAML mutated via board-api. | Churns commits/renders, mixes transient signal with card truth, violates "no network/board calls inside the flock" pressure if misused. |

No existing shared fleet-brake surface exists. board-api is already the runner's control-plane
HTTP dependency (`api()` in runner-agent) and already hosts a per-host state file (`/ready`).

## Recommendation (minimal)

**Option A — new board-api `/brake` endpoint (GET+POST) backed by a state file; runner posts on arm, reads cached.**

This is a NEW board-api endpoint (API surface change) — per task rule it must **not be shipped
unilaterally**. This PR is the concrete proposal; landing needs an explicit decision.

### Option comparison

- **A. `/brake` endpoint (recommended).** Explicit, auditable, tiny, follows `/ready` state-file
  pattern. Clear manual-clear path. Easy to reason about and test.
- **B. Extend `/ready` (add brake to POST payload + add GET /ready aggregate).** Reuses channel but
  conflates readiness with brake and still adds new GET behavior/API shape.
- **C. MDDB ops-event.** Wrong dependency (not on runner path, availability/creds).
- **D. Well-known card / inbox / publish.** Wrong persistence model for a 30-min transient signal.

## Proposed design (Option A)

### Signal

- Producer: a runner that observes a provider rate-limit signature (`finish_pass` -> `ratelimit_record`).
- Signal: `family` (from `_rl_family(ex)`, e.g. `devin`, `opencode`), `sig` (bounded string),
  `host` (reporting runner), `until`/`ttl_s`.
- Write path: **best-effort POST** to board-api `POST /brake` after the local brake is armed.
  Outside the card flock. Fire-and-forget semantics: POST failure is logged and ignored; local
  brake remains the source of truth for this host.

### board-api endpoint (proposed)

`POST /brake` body `{host, family, sig?, ttl_s?, clear?, clear_all?}`
- Validates `host`, `family` (bounded id), caps `ttl_s` to `FLEET_BRAKE_MAX_TTL_S` (default 7200),
  default `FLEET_BRAKE_DEFAULT_TTL_S` (1800, matches runner cooldown).
- Stores under `READY_STATE_DIR/fleet-brake.json` (own lock, same cheap flock discipline as /ready;
  no card files, no render).
- Shape: `{"families": {"devin": {"until": <epoch>, "sig": "...", "by": "idc02", "at": <epoch>, "ttl_s": 1800}}}`
- `clear:true` removes one family; `clear_all:true` removes all. Both require `host` for audit log.
- Idempotent: same family re-arm extends/refreshes `until` (max of existing vs new is also acceptable;
  refreshing is idempotent).

`GET /brake` -> returns only non-expired families plus server `now`. No auth beyond normal read (same as
other GETs). Cheap file read.

Manual clear: `curl -sS -X POST $API/brake -H 'Content-Type: application/json' -d '{"host":"<op>","family":"devin","clear":true}'`
(or clear_all). Max TTL is server-capped so a bad writer cannot stall forever.

### Runner read path

- New local cache `STATE_DIR/fleet-brake-cache.json` = `{"fetched_at": <epoch>, "families": {...}, "source":"board-api"}`.
- `fleet_brake_read()` (outside flock): if cache age < `FLEET_BRAKE_CACHE_S` (default 60s) return
  cached families; else GET /brake with short timeout; on success cache+return; on failure **log and
  return empty (fail open / behave as today)**. Never use a stale failed-refresh cache to block.
- `fleet_brake_blocked()` returns active families from a fresh read/valid cache (server `until` compared
  to local `time.time()`; small skew tolerated given 30-min TTL).
- `claim_pass` / `verdict_pass`: merge local `ratelimit_blocked()` with `fleet_brake_blocked()`. A family
  is blocked if local OR fleet brake says so. Source is logged (`claim pass: rate-limit brake active ... source=local+fleet`).
- `note_defer` reason names source (`fleet brake` vs local) so the board shows why.

### Expiry

- Server stores `until` (epoch) and drops expired families on read/write.
- Runner ignores expired entries.
- Max TTL capped server-side (7200s). Default 1800s.

### Failure modes (must hold)

- **board-api unreachable on POST:** warning log; local brake still armed; other hosts continue as today
  until they see their own 429 (current behavior). No claim blocking.
- **board-api unreachable on GET:** warning log (rate-limited); return no fleet families; runner behaves
  exactly as today (local-only). **Never block claims on a dead advisory.**
- **Stale cache + unreachable:** do not block from stale cache; treat as unreachable.
- **Bad payload / partial write:** server validates; runner ignores malformed cache.
- **board-api state file corrupt:** treat as empty (same as ratelimit_blocked does).
- **Clock skew:** bounded by TTL; server is authoritative for stored `until`.
- **Runaway brake:** max TTL cap + manual clear.
- **Advisory only:** only the devin/family claim is held; other families keep flowing (existing invariant).
- **No flock:** all network calls outside card flock (verdict_pass/claim_pass already do network I/O;
  POST is after local file write in finish path).

### Observability

- Log lines name source and state: `fleet brake armed ...`, `fleet brake read failed ... behaving local-only`,
  `claim pass: rate-limit brake active (['devin']) source=local+fleet`.
- board-api logs POST /brake host/family/ttl/clear.
- `note_defer` reason includes `fleet` when fleet signal contributed.

### Rollout / safety

- Land board-api endpoint first (or together) — runner degrades safely if endpoint missing (GET/POST fail -> local-only).
- No deploy in this PR. No new cards.
- Manual clear documented above.
- kanban-dispatch has its own brake; aligning it is follow-up work (same endpoint can serve it).

## Needs decision

1. **Approve Option A (new `GET/POST /brake` on board-api)** as the fleet signal surface? (recommended)
2. If not, prefer Option B (extend /ready) or another mechanism?
3. Should the runner POST the brake only for `devin` family (the one that is actually fleet-shared/costly) or for any family? (recommendation: post any family, but only devin is the known fleet-shared pool today — posting all is harmless and future-proof.)
4. TTL: keep 1800s default / 7200s cap?

Until decided, this is a proposal PR; do not deploy.
