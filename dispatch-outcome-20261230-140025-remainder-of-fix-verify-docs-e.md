# Dispatch outcome — fix-verify-docs-empty-lesson-audit-artifacts-spec-gap

Card: `fix-verify-docs-empty-lesson-audit-artifacts-spec-gap` (gen-1
spec-gap remainder of `fix-verify-docs-empty-lesson-audit-artifacts`,
root dispatch 20261229-231921, merge `3eff11b9` -> origin/master
2026-12-29 23:31 +07).
Sole uncovered item: post-merge live verification of
`verify-docs.service` on tony-omen. Verification-only dispatch — no
code changes.

## What was verified (all live, on tony-omen via ssh)

1. **Merge + repo-sync precondition met.** On tony-omen
   `~/CascadeProjects/chaba` (the exec checkout the unit runs):
   `git merge-base --is-ancestor 3eff11b9 HEAD` → true; the two
   0-byte files are absent from the working tree
   (`docs/reports/lesson-audit/` has no `lesson-audit-2026-12-1[78].json`);
   `scripts/verify-docs.sh` carries the generated-dir exemption
   (lines ~113-117) and `scripts/lessons-audit.py` carries
   `atomic_write_json` (line 333, used at 463). `chaba-repo-sync.timer`
   last fired 13:01 +07, next 14:02 +07 — the checkout was `behind 156`
   vs origin/master but already past the fix merge (behind-count is
   normal merge-sweep churn, per KNOWN_PITFALLS).

2. **Service run.** `systemctl --user start verify-docs.service`
   (the spec-sanctioned early verification — parent card's `ansible:`
   disposition explicitly allowed one manual start):
   - `systemctl --user show` → `ActiveState=inactive`,
     `Result=success`, `ExecMainStatus=0`, `ExecMainCode=1`.
   - `docs/backups/verify.log` tail: `✓ No empty files found`,
     `Verification completed successfully`, 16376 doc files, all
     critical-dir/SSOT/MCP checks OK.
   - Run envelope emitted by the unit's `ExecStopPost` job-emit hook:
     MDDB job-runs plane shows `verify-docs@tony_omen`
     `ts_start=2026-12-30T14:01:17+07:00`, `rc=0`,
     `service_result=success`, `emit.mddb=self`.

## Caveat on `auto_done_when job_green:verify-docs@tony_omen`

`check_job_green` (scripts/ada/kanban-act.py) requires the trailing
**N=3** run envelopes for the (job,host) pair to all be non-failure.
Current retained history for `verify-docs@tony_omen`:

| ts_start (+07) | rc | note |
|---|---|---|
| 2026-12-20 02:03 | 1 | pre-fix weekly fail |
| 2026-12-27 02:01 | 1 | pre-fix weekly fail (raised timer-alert card) |
| 2026-12-30 14:01 | 0 | this verification run |

Trailing 3 still contain the two pre-fix failures → `job_green` stays
false until **two more consecutive green runs** — i.e. the scheduled
Sundays 2027-01-03 and 2027-01-10 (the job is weekly; there is no way
to manufacture extra envelopes honestly). The parent card's
`auto_done_when` will flip green on its own at that point; nothing
further is required from this card. The spec item itself —
"verify-docs.service on tony-omen exits 0 after merge + repo-sync" —
is verified done.

## Card comms

Progress + result posted to
`fix-verify-docs-empty-lesson-audit-artifacts-spec-gap`; a copy of the
evidence was also posted to the parent card so its review holder sees
the green run.

spec_coverage:
  - item: "Verify: after merge + repo-sync, verify-docs.service on tony-omen exits 0 (auto_done_when job_green:verify-docs@tony_omen)"
    status: done
    note: "live run on tony-omen 2026-12-30T14:01+07: Result=success ExecMainStatus=0; MDDB envelope rc=0 service_result=success; checkout contains merge 3eff11b9, empty files absent. Caveat: job_green needs trailing-3 all-green so parent auto_done_when flips only after Sun 2027-01-03 + 2027-01-10 runs — tracking detail, not a spec gap."

lessons:
- `systemctl --user start` on a oneshot unit is synchronous enough that
  `Result=`/`ExecMainStatus=` are readable immediately after — and the
  rendered `ExecStopPost` job-emit hook means a manual start still lands
  a real run envelope on the MDDB job-runs plane (no separate emit step).
- `job_green:<job>@<host>` defaults to N=3 trailing envelopes — one
  manual green run does NOT flip it when recent history has failures;
  weekly jobs need multiple consecutive greens. Check `scripts/ops/
  job-runs.py list --job <j> --host <h> --since all` before promising
  auto_done_when timing.
- tony-omen `~/CascadeProjects/chaba` being "behind N" vs origin/master
  does NOT mean it lacks a given merge — `git merge-base --is-ancestor
  <sha> HEAD` is the correct check; hourly repo-sync had already
  pulled past 3eff11b9 ~14h after merge.
