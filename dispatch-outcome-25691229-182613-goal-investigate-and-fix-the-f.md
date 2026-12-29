# Dispatch outcome — timer-alert-tony-dell-chaba-services-regen

## What was found

`chaba-services-regen.service` (weekly Sun 05:30, rendered from
`ssot.jobs.yml` job `chaba-services-regen`) failed on 12-28 and 12-29
with `status=1/FAILURE`. The unit's contract: run
`scripts/ada/host-services-cms.py`, which regenerates 11
`services-<host>` CMS pages and POSTs each to MDDB
(`http://100.102.134.91:11027/v1/add`, collection `ada-cms-pages`,
60s timeout); the ExecStart wrapper fails the unit if any
`PUBLISH FAIL` line appears.

Both failing runs show **all 11 publishes failing** — 12-28 all
`timed out` (~18min wall), 12-29 a mix of HTTP 503 / timeout /
conn-reset / conn-refused. That signature matches the **mddb-cms
write wedge on idc03** (incident card
`mddb-cms-wedge-2026-12-29-backlog-full-s-dce1de` +
`mddb-cms-db-bloat-write-wedge-loop`, both closed done 2026-12-29
after emergency compaction 104.5GB→4.9GB; wedge window ~04:14–07:45
ICT). Root cause is a downstream dependency, not a defect in the
regen script or unit.

## What was done

- No code/config changes needed — nothing to fix in the worktree.
- Verified live: `systemctl --user start chaba-services-regen.service`
  at 18:27 ICT — all 11 pages `HTTP 200`, `done in 297.5s`, emit_run
  `{"service_result":"success","rc":0,"mddb":"mddb 200"}`,
  unit `Finished` cleanly. Done-condition satisfied.
- Wrote incident note: `docs/ssot/jobs/ops/2026-12-29-chaba-services-regen-mddb-wedge.yml`.

## How to verify

```
journalctl --user -u chaba-services-regen.service --since "18:25" --no-pager
# expect: 11x "HTTP 200", service_result success rc=0, Finished
```

## spec_coverage

- item: "Inspect systemd journal via journalctl --user -u chaba-services-regen.service on tony-dell"
  status: done
  note: ran locally (dispatch host is tony-dell); both 12-28 and 12-29 failures captured
- item: "Reference CMS timer-timeline-tony-dell"
  status: done
  note: failure signature corroborated by mddb wedge incident cards; journal + job-runs.jsonl are the primary evidence
- item: "Root cause of non-zero exit identified and resolved"
  status: done
  note: root cause = mddb-cms write wedge on idc03 (already remediated by compaction cards); no repo change required
- item: "Subsequent run of the service completes successfully"
  status: done
  note: manual systemctl --user start at 18:27 ICT → all 11 pages HTTP 200, rc=0, service_result=success

## lessons

- `chaba-services-regen` fails the whole unit on ANY `PUBLISH FAIL` line — all-or-nothing over 11 sequential 60s-timeout POSTs to mddb :11027; an mddb wedge turns one dependency outage into a guaranteed unit failure.
- Timer-alert cards for publish-style jobs: check the publish target's health FIRST (here `curl :11027/v1/health`) before reading script code — the script was never the bug.
- Dispatch host for tony-dell cards may BE tony-dell — `hostname` before assuming ssh is needed.
