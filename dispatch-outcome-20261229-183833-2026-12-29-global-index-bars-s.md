# Dispatch outcome — global-index-bars post-fetch SYN-SENT hang

Card: `global-index-bars-hangs-post-fetch-on-sy-a3f10c` (OPS-3600)
Commit: `aad932361ac` on `dispatch/20261229-183833-2026-12-29-global-index-bars-s`

## Root cause

The unit (`systemd/generated/tony_dell/global-index-bars.service`,
`TimeoutStartSec=900` shared across both ExecStart steps) runs
`fetch_global_indexes.py` then
`fetch_global_indexes_wave2.py --only bovespa,msci_em,ftse`. Every
`urlopen` in `fetch_global_indexes.py` already has `timeout=30` — that
script was not the hang.

`fetch_global_indexes_wave2.py` writes
`data/global_indexes_wave2_fetch.json` ("wrote fetch.json" in the
spec's log) **before** its `set.csv` bootstrap block. When `set.csv` is
thin/missing (<500 rows) it calls
`ff._fetch_zip(ff.SIAM_FULL, timeout=600)` (~102MB, since 2000) then
`ff._fetch_zip(ff.SIAM_YEAR, timeout=300)`. `urlopen(timeout=N)` bounds
each socket operation, not the call:
`socket.create_connection` retries **every** resolved address with the
full timeout each, so a blackholed route — the observed SYN-SENT to
159.69.202.225:443 for ~15min — can burn 600s×N, and the second fetch
adds up to 300s more. Combined with the first script's runtime this
exceeds the 900s `TimeoutStartSec`; systemd SIGKILLs the unit and
reports `service_result=timeout` even though all data landed.
`job-emit.py` (ExecStopPost) is already bounded (timeout=15 + bounded
retries) and was not the culprit.

## Fix

`experiments/gold-thb-usd-causality/live/fetch_global_indexes_wave2.py`:

- Extracted the bootstrap into `_siamchart_bootstrap(set_path)`.
- Fast TCP probe (`socket.create_connection` to siamchart:443,
  timeout=10) before the 102MB pull — a dead route now fails in
  seconds instead of per-address connect timeouts.
- Per-call timeouts clamped to remaining budget
  (`min(600|300, left)`).
- `SIGALRM` hard cap on the whole bootstrap block — the only bound that
  covers DNS, multi-address connects, and stalled reads that per-op
  socket timeouts cannot. Budget = `min(BOOTSTRAP_CAP_S=240,
  UNIT_BUDGET_S=600 - elapsed)`; both env-overridable
  (`GLOBAL_INDEX_BOOTSTRAP_CAP_S`, `GLOBAL_INDEX_WAVE2_BUDGET_S`).
  Skips cleanly when <30s remains; aborts with a logged
  `TimeoutError` rather than hanging.

No change to `ssot.jobs.yml` or the rendered unit — the exec checkout
on tony-dell picks this up via `chaba-repo-sync.timer`; nothing to
install.

## Verification

- `python3 -m py_compile` clean.
- Live exercise (this host, tempdir): full bootstrap path ran end-to-end
  against real siamchart (6344 + 239 rows merged) — code path works.
- Budget-exhausted → "bootstrap skipped" log, no network.
- Probe failure (patched `create_connection` → OSError) → "siamchart
  unreachable — skip bootstrap".
- Hung `_fetch_zip` (sleep 60) under 31s budget → SIGALRM aborted at
  exactly 31.0s with `set.csv bootstrap aborted: siamchart bootstrap
  budget exhausted`, process exited 0-path.

## spec_coverage

- item: "Find the untimeoutd connect, add timeout"
  status: done
  note: untimeoutd path was the siamchart bootstrap's per-op-only
  timeouts; now probe + clamped timeouts + SIGALRM wall-clock cap.
- item: "or add TimeoutStartSec-aware emit so fetch success is not
  reported as job failure"
  status: done
  note: script now hard-exits before the 900s unit budget is consumed,
  so `service_result=timeout` can no longer mask a successful fetch;
  emit itself needed no change (it was already bounded and truthful).

## lessons

- `urlopen(timeout=N)` is per-socket-op, not per-call —
  `socket.create_connection` retries every getaddrinfo result with the
  full timeout each; blackholed routes multiply it. For unit-wrapped
  fetchers, a SIGALRM wall-clock deadline is the only airtight bound.
- systemd `TimeoutStartSec` is shared across `bash -c "cmd1; cmd2"` —
  post-fetch cleanup/bootstrap steps inherit whatever the fetches left.
- Check the LAST network call in a unit's ExecStart when "fetch ok but
  job timeout" is reported — the hang is usually after the JSON/report
  write, not in the fetch itself.
