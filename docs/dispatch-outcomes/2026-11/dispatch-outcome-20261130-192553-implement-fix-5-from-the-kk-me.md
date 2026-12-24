# Dispatch outcome — implement fix #5 from the KK memory-retrieval RCA

**Task:** bounded checker script + tests + runbook for dead-queue growth
and `RPCResponseTooLargeError` 502 rate, with threshold rationale;
validated read-only against live state on idc02 and mn01.
**Scope kept:** this worktree only — no commits, pushes, deploys,
host/board/cloud/ledger writes, no notebooklm-rest config changes, no
repair of notebook 663ef269.

## What was delivered

| File | Purpose |
|---|---|
| `scripts/ada/nlm-queue-watch.py` | Bounded read-only checker (new, ~410 lines). Five probes: REST `/health`+`/health/auth`, dead-queue stats computed **inside** the container (12MB file never crosses the wire), live-queue oldest-pending age vs the 900s keepalive cadence, `podman logs` RPC/502/chat-ask counts over a capped window, and mn01 `journalctl` consumer-side `notebooklm failed` counts. Exit 0/1/2 = ok/warn/crit, `--json` mode, delta-vs-state tracking via `~/.cache/nlm-queue-watch.json`. Every remote call hard-timed-out; `--window-hours` capped at 168. |
| `tests/ada/test_nlm_queue_watch.py` | 25 offline unittest cases — all ssh/http/state surfaces stubbed; covers every threshold boundary, delta tracking, window clamp, JSON shape, exit-code mapping. |
| `docs/kb/notebooklm-deep-tier-watch.md` | Runbook — per-check surface table, threshold rationale grounded in RCA evidence, run commands, read-only validation commands with expected outputs, per-signal triage guide. |
| `docs/ssot/jobs/ada/2026-11-30-nlm-deep-tier-watch.yml` | Job trail per dispatch convention. |

## Threshold rationale (summary — full text in runbook)

- Dead count **≥1900 → crit**: `_DEAD_MAX=2000` in `app.py` trims oldest
  entries past the cap, so the file stops being a complete loss ledger
  at ~95% full (baseline 1343).
- Dead delta **>0 → warn**: dead letters are permanent rejections;
  steady state must be zero.
- Live queue oldest **≥1h warn / ≥6h crit**, depth **≥100 warn**: healthy
  queue drains every 900s keepalive; queue itself is unbounded.
- `RPCResponseTooLargeError` **≥1 warn / ≥3 per window crit**: each is a
  user-visible 502; `chat/ask` volume ~2/day so counts dominate.
- chat/ask 502 rate **≥50% warn / ≥80% crit**, min-4-ask sample floor.
- Consumer `notebooklm failed` **≥3/window warn** (observed floor 0/day).
- Unreachable probes → **warn**, never silent.

## Live read-only validation (2026-11-30 ~13:05Z)

```
$ python3 scripts/ada/nlm-queue-watch.py --window-hours 72 --no-state
nlm-queue-watch crit at 2026-11-30T13:04:50+00:00 (window 72h)
  [  ok] rest_health: auth=ok queued=0
  [  ok] dead_queue: 1343 dead letters (12156466B), newest 2026-11-25T14:51:18.584557+00:00
  [  ok] live_queue: queue empty
  [crit] rpc_502_rate: RPCResponseTooLargeError x3 >= 3; chat/ask 502 rate 75%
  [  ok] consumer_symptoms: 0 consumer failure lines in 72h
EXIT=2
```

The `crit` is **correct**: the checker is detecting the still-open
`663ef269` pathology from the RCA (3 `RPCResponseTooLargeError` +
75% `chat/ask` 502 rate in 72h — RCA fix #2 not yet done). The 24h
window run exits 0 because those errors are 24–72h old. Dead-file
baseline confirmed live: **1343 entries / 12,156,466 bytes** —
`retired_backlog` 1341 + `permanent_rejection` 2, all notebook
`663ef269`, newest `dead_at` 2026-11-25T14:51Z — matching RCA exactly.
Delta tracking verified: second run reports `delta +0` and writes
`{"dead_queue": {"count": 1343, "at": ...}, "last_run": ...}`.
mn01 consumer side: 0 `notebooklm failed` lines in 72h.

## Bugs caught by live validation (fixed before finish)

1. `grep -c` exits 1 on zero matches → consumer/log-scan checks
   false-failed on quiet days. Fixed with `|| true` on all remote greps.
2. Multi-line python snippet passed via `json.dumps` quoting arrived at
   the remote shell with literal `\n` → syntax error. Fixed by
   base64-encoding the snippet (`base64 -d | exec` inside container).

## Verification commands

```bash
python3 -m pytest tests/ada/test_nlm_queue_watch.py -q   # 25 passed
python3 scripts/ada/nlm-queue-watch.py --window-hours 72 --no-state
python3 -c "import yaml; yaml.safe_load(open('docs/ssot/jobs/ada/2026-11-30-nlm-deep-tier-watch.yml'))"
```

## Not done (out of scope / follow-ups)

- **Not wired to a timer.** Needs a `ssot.jobs.yml` entry + host
  approval (suggested: daily on idc03 next to `burn-watch` /
  `disk-trend-watch`, `--json` → board-api `/comment` on breach).
- **Deployed-vs-repo drift noted:** idc02's `/app/app.py` is newer than
  `stacks/tony-dell/notebooklm-rest/app.py` (has the dead-letter logic
  the repo copy lacks). Syncing the repo copy is a follow-up — the
  checker targets deployed behavior, so it is unaffected.
- Notebook `663ef269` repair remains RCA fix #2; this checker will keep
  reporting `crit` on `rpc_502_rate` until that lands — expected.
