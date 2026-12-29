# Dispatch outcome — timer-alert-tony-omen-ssot-mddb-sync

## What was found

`ssot-mddb-sync.service` on tony-omen failed with exit-code 2 because its
upstream — `mddb-cms.service` on idc03 (`http://100.102.134.91:11027`) —
was wedged. The retained journal (tony-omen's user journal only goes back
to the 12-28 boot, so the literal 12-27 00:21 run is gone) shows two
identical failures on 12-29: the 00:03 timer run aborted after 297/7235
files and the 07:44 run after 0/7020, both via the script's circuit
breaker after 10 consecutive `/v1/add` failures returning 503
(write-admission saturation) then 404. idc03's journal shows
`mddb-cms` SIGKILL-restarted 12-28 09:05 and running clean since
12-29 10:31 — a transient upstream outage, not a defect in the sync job.

## Result / verification

- Manual `systemctl --user start ssot-mddb-sync.service` on tony-omen at
  17:13 +07 → `Result=success`, `ExecMainStatus=0`, finished 17:17:32,
  `Files synced: 7153/7152`, job-emit `"mddb": "mddb 200"`.
- Timer armed, next elapse 2026-12-30 00:04 +07. No code/unit changes
  made — nothing to fix on the omen side.

## Deliverables

- Diagnosis: `reports/2026-12-29-ssot-mddb-sync-tony-omen-diagnosis.md`
- This outcome doc.

## spec_coverage

- item: "documented diagnosis of the exit-code failure in the journal"
  status: done
  note: reports/2026-12-29-ssot-mddb-sync-tony-omen-diagnosis.md —
  journal retained only post-12-28-boot, so 12-27 run is gone; two
  identical 12-29 failures document the same exit-2 path.
- item: "verified fix or manually triggered successful run of the service"
  status: done
  note: manual start 17:13 +07 → Result=success rc=0, 7153 files,
  mddb 200 (journal evidence above).

lessons:
- tony-omen user journal is volatile — only current boot retained
  (~1 day); timer-alert cards older than that can't be journal-verified
  on-host, diagnose from the most recent identical failure instead.
- ssot-mddb-sync exit-2 = circuit breaker on MDDB /v1/add failures;
  check mddb-cms.service on idc03 first — it's a known chronic wedge.
