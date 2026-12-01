# NotebookLM deep-tier watch — dead-queue growth + RPC 502 rate

Runbook for `scripts/ada/nlm-queue-watch.py` — the standing read-only
checker for the NotebookLM deep tier (L3). Born from the KK
memory-retrieval RCA (fix #5): the deep tier rotted silently for ~4 weeks
— 1,343 source-adds dead-lettered while `chat/ask` began 502ing with
`RPCResponseTooLargeError` — and nothing was watching either signal.

## What it watches

| Check | Surface | Signal |
|---|---|---|
| `rest_health` | `GET http://idc02:3011/health` + `/health/auth` | auth status, live write-queue depth (`queued_writes`) |
| `dead_queue` | `podman exec notebooklm-rest` stats over `/data/write_queue.dead.json` | dead-letter count/bytes/reasons + delta vs last run |
| `live_queue` | `write_queue.json` oldest pending age | flush lag vs the 900s keepalive cadence |
| `rpc_502_rate` | `podman logs --since <window> notebooklm-rest` | `RPCResponseTooLargeError`, `502 Bad Gateway`, `chat/ask` counts + 502 rate |
| `consumer_symptoms` | `journalctl --user -u ada-ha-{tony,michael}` on mn01 | `notebooklm failed` lines — the consumer-side symptom |

Every probe is read-only: unauthenticated GETs, `podman logs`, remote
`python3 -c` stats computed inside the container (the ~12MB dead file
never crosses the wire), and `journalctl` counts. Hard timeouts on every
ssh/HTTP call; `--window-hours` capped at 168. Exit code: 0 ok, 1 warn,
2 crit.

## Threshold rationale

Evidence baseline (RCA, 2026-11-30): dead file held **1,343** entries
(12.1MB), all `kind:"text"` on notebook `663ef269`, reasons
`retired_backlog` 1341 + `permanent_rejection` 2, newest `dead_at`
2026-11-25T14:51Z. Live queue empty. Logs: 3 `RPCResponseTooLargeError`
in ~48h, 3/4 `chat/ask` = 75% 502 on the sick notebook while Michael's
notebook answered 200.

- **Dead count ≥ 1900 → crit.** `_DEAD_MAX=2000` inside `app.py` trims
  the oldest entries past the cap, so the file stops being a complete
  loss ledger at ~95% full. At 1343 baseline there is ~550 entries of
  headroom; crossing 1900 means history is already being dropped.
- **Dead delta > 0 → warn.** Dead letters are *permanent* rejections
  (`FAILED_PRECONDITION`, exhausted attempts) — every new one is a
  source write that will never land. Any growth since the last check is
  worth a look; it does not need a rate threshold because the steady
  state should be zero.
- **Live queue oldest ≥ 1h → warn, ≥ 6h → crit; depth ≥ 100 → warn.**
  The keepalive flushes every 900s and only stops early on transient
  upstream failure, so a healthy queue is empty or minutes old. 1h ≈ 4
  missed flush cycles; 6h means the flush has been stuck for a working
  day. Depth 100 is far above steady state (~0–2) and the queue itself
  is unbounded — depth is the disk/ memory risk, age is the
  stuck-flush signal.
- **`RPCResponseTooLargeError` ≥ 1 → warn, ≥ 3 per window → crit.** Each
  occurrence is a user-visible 502 on deep recall. Volume is tiny
  (~2 `chat/ask`/day fleet-wide), so a single hit in 24h is already
  abnormal — the RCA saw 3 in 48h.
- **chat/ask 502 rate ≥ 50% (min 4 asks) → warn, ≥ 80% → crit.** Rate
  alone is noise below 4 samples; above that, half of deep-recall asks
  failing is degraded service, 80% is effectively down. Count and rate
  thresholds are OR'd — either alone can trip.
- **`notebooklm failed` ≥ 3 per window on mn01 → warn.** Consumer-side
  catch for failures that never reach the REST logs (connectivity,
  client-side). Observed floor is 0/day; the Nov-23/24 migration window
  produced ~7 in 14d.
- **Unreachable probe → warn, never silent.** A checker that cannot see
  the host reports `warn` with the error in `detail`, so observability
  gaps surface as degraded checks rather than false greens.

## Running it

```bash
# from any host with ssh access to idc02 + mn01 and tailnet to idc02:3011
python3 scripts/ada/nlm-queue-watch.py            # human report
python3 scripts/ada/nlm-queue-watch.py --json     # machine-readable
python3 scripts/ada/nlm-queue-watch.py --window-hours 72 --no-state
```

State file `~/.cache/nlm-queue-watch.json` (override `NLM_STATE`) records
the last dead-count so growth is a delta, not an absolute. `--no-state`
skips it (first-run semantics: no delta).

Suggested wiring (NOT installed by this change — needs a host job
declaration + approval): daily timer on idc03 next to the other
`*-watch` jobs, `--json` into the ops digest or a card comment on
breach, same shape as `burn-watch.py`.

## Read-only validation commands + expected output

```bash
# 1. Unit tests (offline, stubbed)
python3 -m pytest tests/ada/test_nlm_queue_watch.py -q
# expected: 25 passed

# 2. Dead-queue file stats (what the checker sees on idc02)
ssh idc02 'podman exec notebooklm-rest python3 -c "
import json,os,collections
d=json.load(open(\"/data/write_queue.dead.json\"))
print(len(d), os.path.getsize(\"/data/write_queue.dead.json\"))"'
# expected (2026-11-30): 1343 12156466

# 3. Live queue + auth probe
curl -s http://100.123.163.11:3011/health/auth | python3 -c \
  "import json,sys; d=json.load(sys.stdin); print(d['auth'], d['queued_writes'])"
# expected: ok 0

# 4. RPCResponseTooLargeError rate in REST logs
ssh idc02 'podman logs --since 24h notebooklm-rest 2>&1 | grep -c RPCResponseTooLargeError || true'
# expected: 0 on quiet days; 1-3 while notebook 663ef269 is sick
# (3 observed 2026-11-28/29; 0 in the 24h before 2026-11-30T13:05Z)

# 5. Consumer-side failures on mn01
ssh mn01 'journalctl --user -u ada-ha-tony.service -u ada-ha-michael.service \
  --since "24 hours ago" --no-pager -o cat | grep -c "notebooklm failed"'
# expected: 0 on a healthy day

# 6. Full checker, live read-only run
python3 scripts/ada/nlm-queue-watch.py --window-hours 72 --no-state
# expected: per-check [ok/warn/crit] lines; never writes remote.
# NOTE: while notebook 663ef269 is sick (RCA fix #2 open) the
# rpc_502_rate check legitimately reports crit and the script exits 2 —
# that IS the alert working, not a checker bug. Observed 2026-11-30:
#   ok rest_health / ok dead_queue (1343, delta n/a) / ok live_queue /
#   crit rpc_502_rate (x3 RPCResponseTooLargeError, 75% ask 502) /
#   ok consumer_symptoms -> exit 2
```

## Triage guide

- **`dead_queue` warn/crit** → inspect `dead_reason` mix in the metrics:
  `permanent_rejection` spikes mean upstream started refusing sources
  (check notebook health, quota, the `663ef269` pathology from the RCA);
  `attempts_exhausted` means transient failures are outliving 5 tries —
  look at `last_error` samples in the dead file.
- **`live_queue` warn/crit** → check `/health/auth` `auth` field first
  (expired auth stalls the whole flush), then `last_keepalive` in the
  same response, then upstream reachability. Do NOT hand-edit
  `write_queue.json` — entries are retried by design.
- **`rpc_502_rate` warn/crit** → confirm the 502s are
  `RPC GET_CONVERSATION_TURNS (RPCResponseTooLargeError)` (notebook-side
  oversized response — notebook `663ef269` is the known case; repair is
  RCA fix #2, out of scope here) vs other RPC errors. A rising 502 rate
  on *multiple* notebooks points at the account/session, not one
  notebook.
- **`consumer_symptoms` warn** → correlate with `rpc_502_rate` and
  `rest_health`; isolated `All connection attempts failed` lines are
  usually tailnet blips, sustained `502`/`RPCResponse` lines mean the
  deep tier is down for voice users.
