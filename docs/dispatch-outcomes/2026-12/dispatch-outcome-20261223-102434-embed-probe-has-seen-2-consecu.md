# Dispatch outcome — embed-path-outage-mddb-vector-search-fai-0eebca

## Summary

Investigated the embed-probe outage card (MEM-3090). The reported failures are real but
**already recovered**: `mddb-embed-probe.service` on idc03 has logged `embed_probe=ok`
on every run since 07:50 ICT today (latest 10:18:47, 3181ms), and live re-verification
in this session shows the whole path healthy:

- `POST :11436/api/embed` → 200 in **0.16s**
- `POST :11023/v1/search` (collection `ada-ha-bank-general`) → 200 in **0.14s**
- embed-pool-shim unit: active, no crash loop (only a benign BrokenPipeError from a
  client disconnect at 10:00)

## What actually happened (root cause)

The card was auto-filed at 02:31 ICT from the probe's dedup window (~02:16–02:31).
Journal for `mddb-embed-probe.service` shows a **chronic flapping pattern overnight**
(02:31, 04:48, 05:32, 06:00, 06:17, 06:31, 06:48–06:51, 07:05, 07:19, 07:33 ICT):
each FAIL is `embed_probe=FAIL ~16000ms` = HTTP 504 from embed-pool-shim at its
`TIMEOUT_S=16` ceiling, while the vector-search request itself returns HTTP 400.

Mechanism: the **primary upstream `http://100.75.102.88:11434` (tony-omen) is
dead-while-reachable** — `/api/version` answers (0.40.3) but `/api/embed` requests
hang until timeout. Shim stats at investigation time: `consec=785 fails`,
`dead=true` (self-marked, flapping in/out of the dead window). Every embed that
races the primary burns up to 16s; during the overnight window the defer tier was
also thin (con01 `100.72.146.39` timing out, idc03-local `:11440` returning 503 —
both confirmed DOWN by `embed-upstream-watch` at 09:42/09:57/10:12), so requests
that lost the race to tony-omen 504'd. Leader/cms embed queues were deep
overnight (cms up to ~750/4000, leader ~200/1000) and have since drained to 0.

`embed-upstream-watch.service` already detected and filed `dead-reachable:100.75.102.88`
to the inbox at 09:57 ICT (deduped at 10:12) — the alerting loop worked; no new
card filed to avoid duplicating it.

## Current state / residual risk

- tony-omen embed remains degraded: ollama process answers but embed inference
  stalls (host was also flagged overloaded, load/core 0.84>0.8, at dispatch time).
  The shim keeps it as the sole *primary* upstream and dead-marks it; while marked
  dead, traffic flows to defer tier (idc02, kk-mac, tony-dell — all currently `up`
  per watch, though idc02 probes are slow: 6–16s).
- idc03-local `:11440` defer upstream is persistently DOWN (503, consec=306 in shim
  stats) — dead config worth pruning, but harmless since it's only a defer entry.
- con01 `:11434` defer upstream intermittently times out.

If tony-omen's ollama stays wedged, the residual risk is thin defer capacity on
idc02 (slow probes) — worth a look if probe flaps resume.

## spec_coverage

- item: "Check systemctl --user status embed-pool-shim on idc03; curl :11436/health; journalctl -u embed-pool-shim -u mddb-cms -u mddb"
  status: done
  note: all three run; shim active, /health ok with full upstream stats; journals show transient 504 window, now clean.
- item: "Diagnose the 2 consecutive vector-search failures"
  status: done
  note: root cause = tony-omen primary upstream dead-while-reachable hanging embeds to the 16s shim timeout; self-recovered, probe ok since 07:50 ICT.
- item: "Restore embed path / file follow-up if needed"
  status: done
  note: path verified healthy live (embed 0.16s, search 0.14s); upstream-watch already filed dead-reachable alert for tony-omen — no duplicate card.

## How to verify

```
curl -s -m 10 http://100.102.134.91:11436/health | jq .stats
curl -s -m 20 -X POST http://100.102.134.91:11023/v1/search \
  -H 'Content-Type: application/json' \
  -d '{"collection":"ada-ha-bank-general","query":"test","limit":1}'
ssh idc03 'journalctl --user -u mddb-embed-probe.service --since "1 hour ago" --no-pager | tail'
```

## Lessons

- `embed_probe=FAIL ~16000ms` = shim `TIMEOUT_S=16` ceiling, not an mddb fault — the vector-search 400 is downstream of the embed 504.
- tony-omen ollama can be dead-while-reachable: `/api/version` 200 but `/api/embed` hangs; check embed latency, not just liveness.
- Overnight embed flapping correlates with thin defer tier — con01 timeout + idc03 :11440 503 left only idc02/kk-mac/dell to absorb load.
- embed-upstream-watch already files dead-reachable inbox alerts ~15min cadence — check its journal before filing a duplicate card.
