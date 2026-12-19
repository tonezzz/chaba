# Dispatch outcome — job-run-wrapper-marks-successful-jobs-fa-98dc01

## What was found

Verified the card's premise against code before changing anything:

- `scripts/ops/job-emit.py` (the ExecStopPost "wrapper" for every
  `emit_run` ssot.jobs job) **already never fails a job** — it exits 0
  on any sink failure and render-jobs.py prefixes ExecStopPost with
  `-`. Option (a) "warn-only mddb post in wrapper exit code" was
  already satisfied.
- The `rc=1 / service_result=exit-code` in the envelopes is the **job
  process's own exit code**: job scripts whose MDDB/board-api publish
  leg fails exit nonzero (e.g. `free-models-feed.py` returns 1 when
  the /inbox post fails; `news-flood-fetch.py` tracebacks on a refused
  `/add`). For those jobs the MDDB write IS the deliverable, so the
  unit failure is real — the gap was that the emit sink status
  (`mddb_error`) lived only in the journal line, never in the durable
  `job-runs.jsonl` / MDDB `job-runs` record, so consumers couldn't
  correlate report-plane degradation with the job verdict.

## What changed (commit c2480d9a279 on dispatch branch)

- `scripts/ops/job-emit.py`
  - Envelope gains `emit`: `{"jsonl": "ok"|"error: ..",
    "mddb": "ok"|"skipped"|"error"|"self"}` — separates job_ok
    (rc/service_result, unchanged) from report_ok.
  - `emit()` reordered: MDDB mirror first (with retry), JSONL append
    second, so the local record carries the FINAL mddb status — the
    durable correlation the outage lacked. MDDB doc carries
    `emit.mddb="self"` (a landed doc proves its own sink).
  - `_mirror_mddb_retry()`: bounded backoff `0,5,15s` (option c),
    tunable via `JOB_EMIT_MIRROR_RETRY_DELAYS` (`"0"` = single-shot);
    total added delay stays inside the ExecStopPost budget.
- `docs/ssot/infrastructure/ssot.jobs.yml` — `emit_run:` doc records
  the warn-only guarantee + emit{} semantics + retry knob.
- `tests/ops/test_job_emit.py` — pins emit block in JSONL record,
  mirror retry success-after-flakes, MDDB doc `emit.mddb="self"`.
- `docs/ssot/jobs/ops/2026-12-19-job-emit-report-semantics.yml` —
  trail doc with the full decision rationale.

## Decision (options from spec)

Implemented **(b) separate job_ok vs report_ok + (c) retry with
backoff**. Deliberately did NOT suppress rc!=0 in job-health-sweep /
job-run-distill — the unit failure is real; the fix makes the
infra-correlation visible (`emit.mddb=error` next to `rc!=0`) rather
than hiding the verdict. If sweep noise during infra outages still
hurts, a follow-up could teach job-run-distill to downgrade
emit.mddb=error streaks to one infra card — noted in the trail doc,
not implemented.

## Verify

- `python3 -m pytest tests/ops/test_job_emit.py tests/ops/test_jobruns.py -x -q` → 28 passed
- `python3 scripts/render-jobs.py --check` → OK 542 jobs, 8 hosts
- `JOB_RUNS_JSONL=/tmp/je-test.jsonl JOB_EMIT_MIRROR=0 python3 scripts/ops/job-emit.py --job selftest --host con01 --kind ansible-run --rc 0 --result run` → JSONL line carries `"emit": {"jsonl": "ok", "mddb": "skipped"}`
- Post-merge live check: next timer fire's job-runs.jsonl line should show `"emit": {"jsonl": "ok", "mddb": "ok"}`; the MDDB job-runs doc should carry `emit.mddb="self"`.

lessons:
- job-emit.py already exits 0 on sink failure — "wrapper marks jobs failed" claims should be verified against ExecStart rc before assuming the emit layer is at fault; the rc is the job script's own exit.
- job-runs.jsonl is written by ExecStopPost AFTER the unit stops — sink status can only be stamped into the record by ordering mirror-then-append, and the MDDB doc can never contain its own post result (use emit.mddb="self").
- tests that exercise emit() must set JOB_RUNS_JSONL to tmp_path or they append into the real ~/var/chaba/reports/job-runs.jsonl.
