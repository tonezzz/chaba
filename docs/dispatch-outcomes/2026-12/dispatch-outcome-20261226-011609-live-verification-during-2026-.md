# Dispatch outcome — embed-pool-overflow-tier-redundancy-repair (OPS-3224)

Card: `docs/ssot/kanban/cards/embed-pool-overflow-tier-redundancy-repair.yml`
Branch: `dispatch/20261226-011609-live-verification-during-2026-` (1 commit, not pushed)
Trail doc: `docs/ssot/jobs/monitoring/2026-12-26-embed-overflow-tier-redundancy.yml`

## What was found (live diagnosis on idc03 — the producer host; loopback
## legs 127.0.0.1:11446/:11447/:11440 are only meaningful there)

| leg | verdict | evidence |
|---|---|---|
| idc02 `100.123.163.11:11434` | able, recovered | probe 85ms–2.5s (was ~10.6s on 12-24); capacity record fresh |
| con01 `100.72.146.39:11434` | able but marginal | probe 5.5s/8.9s/11.6s/13.9s/timeout across ticks — straddles the 16s pool timeout (2-core CPU cap is declared policy) |
| tony-dell `127.0.0.1:11446` (idc03 ssh -L tunnel) | warm-only leg | tunnel healthy (/api/version 21ms); cold embed **29.0s > 16s timeout** — can never serve cold; warm embed 139ms–6.3s |
| kk-mac `127.0.0.1:11447` (admission shim) | down — host off tailnet | shim active, correctly denies: heartbeat_stale (last beat 2026-12-25T13:15Z, ~5h+) + disk_low (14GB < 20GB floor); ping/ssh to 100.108.217.17 dead. Physical wake needed — not remotely repairable |
| nest-bridge `100.102.134.91:11440` | idle-by-design | service active, `worker_alive=false`, 0 workers — instant 503 is its contract when no browser/nest worker is attached |

## Repairs applied

1. **con01 capacity producer revived** — `embed-pool-capacity-con01.timer`
   was `active (elapsed)`, Trigger n/a, last fire 2026-12-22: a
   monotonic-only timer (OnBootSec+OnUnitActiveSec) that misses its
   re-arm window goes permanently elapsed. Ran the service once → timer
   re-armed, now firing every 2min; MDDB `embed-pool-capacity` record for
   con01 verified fresh (age 22s) in shim /health.
2. **tony-dell bge-m3 warmed** — embed through :11446 with keep_alive;
   warm probes now 139ms–6.3s. Env `OLLAMA_KEEP_ALIVE=30m` caps residency
   (~30m sliding); durable fix filed as **OPS-3402** (pin-bge-m3-resident-
   on-tony-dell…, queued, spec_verified + ansible disposition set) using
   the omen `ollama-warm-bge` precedent.
3. **SSOT/watch reconciliation (the "explicit capacity decision")** —
   `ssot.embed-pool.yml` gains `pool.watch.opportunistic_defer_upstreams`
   declaring the nest bridge opportunistic; `embed-upstream-watch.py`
   still probes every defer leg but counts only guaranteed-redundancy
   legs toward overflow-tier-down/thin. tony-dell's host note records the
   cold-29s/warm-139ms measurement. 4 new tests; 19 passed.

## Verification

- New watch run on idc03 (script+SSOT copied to /tmp/euw): **3/4 counted
  able** (idc02, con01, dell) — 0 findings, rc=0.
- Producer ticks (old script until merge+sync — counts bridge, still
  conservative): 01:36 tick 2/5 able 0 findings; **01:51 tick 3/5 able
  0 findings** — alert clear for two consecutive producer ticks.
- `embed-pool-render.py --check` OK; rendered defer list unchanged
  (watch block does not affect pool membership).

## spec_coverage

- item: "Diagnose why each declared overflow upstream is dead/degraded"
  status: done
  note: per-leg table above + trail doc; con01 timer-elapsed root cause, dell cold-vs-warm split, kk-mac off-tailnet + admission deny reasons, bridge zero-worker contract all verified live.
- item: "Reconcile SSOT versus actual intended capacity"
  status: done
  note: pool.watch.opportunistic_defer_upstreams declares nest-bridge non-redundancy; dell warm-only caveat + kk-mac member-device status documented in ssot.embed-pool.yml.
- item: "Repair through the existing embed-pool/ollama Ansible automation where possible"
  status: partial
  note: con01 producer revived via systemctl (no ansible playbook owns that timer's re-arm); dell warmth is request-level keep_alive, durable pin needs a new job → filed OPS-3402 (ansible: jobs-units-converge.yml). kk-mac needs physical access — outside automation reach.
- item: "Do not blindly restart or remove user workloads; preserve evidence"
  status: done
  note: no restarts of user workloads; only a oneshot capacity-producer start + read-only probes; evidence in trail doc.
- item: "Done when watch reports at least declared overflow redundancy or SSOT corrected with explicit capacity decision, alert clear two producer ticks"
  status: done
  note: 3/4 counted able under new semantics (3/5 under old); ticks 01:36 + 01:51 both 0 findings.

## Follow-ups filed

- OPS-3402 `pin-bge-m3-resident-on-tony-dell-for-the-a3cddf` — warm-pin job (queued).
- Not carded (noted in trail doc): monotonic-timer elapsed trap is systemic
  for OnBootSec+OnUnitActiveSec-only timers; kk-mac needs physical wake +
  disk cleanup (14GB free).

lessons:
- "embed-upstream-watch defer probes only mean anything on idc03 — 127.0.0.1 legs refuse everywhere else; run diagnostics there, not on the dispatch host."
- "Monotonic-only systemd timers (OnBootSec+OnUnitActiveSec, no OnCalendar) go permanently 'elapsed' if they miss the re-arm window — revive by starting the .service once; audit other 2min cadence jobs if it recurs."
- "Ollama /api/embed ignores request keep_alive (env OLLAMA_KEEP_ALIVE caps residency) — request-level pins that 'took' may still expire at the env default; verify via /api/ps expires_at."
- "A defer leg whose cold path exceeds EMBED_POOL_TIMEOUT_S is warm-only capacity — check cold embed latency before counting a host as redundancy."
