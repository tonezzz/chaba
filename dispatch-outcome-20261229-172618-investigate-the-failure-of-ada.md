# Dispatch outcome — timer-alert-idc03-ada-spend-ledger

Date: 2026-12-29 · Card: timer-alert-idc03-ada-spend-ledger · Host: idc03 · Repo: chaba

## Root cause

`ada-spend-ledger.service` exit-code failures are **not a bug in
`scripts/ada/spend-ledger.py`** — every failure is in `publish()`, the
final step that POSTs the rendered page to mddb-cms
(`http://100.102.134.91:11027/v1/add`, collection `ada-cms-pages`).

Evidence (`/home/tony/var/chaba/reports/job-runs.jsonl` on idc03,
`job_id=ada-spend-ledger`):

| run (ICT) | result | duration | error |
|---|---|---|---|
| 12-21 … 12-26 23:53 | success | 2–34s | — |
| 12-27 23:51 | exit-code | 122s | TimeoutError (socket recv) |
| 12-28 07:54 | exit-code | 122s | TimeoutError |
| 12-28 23:54 | exit-code | 17s | HTTP 503 |
| 12-29 07:37 | exit-code | 143s | TimeoutError (inside mddb-cms wedge 04:14–07:45) |
| 12-29 17:27 (manual) | **success** | 2s | — |

The 12-27 23:53 journal entries cited by timer-sentinel have rotated
out of the user journal, but the job-runs ledger shows the identical
signature (122s hang -> exit 1) for that run.

Underlying cause is the mddb-cms incident already carded and resolved
as `mddb-cms-wedge-2026-12-29-backlog-full-s-dce1de` (OPS-3599):
mddb.db had regrown to ~96–104 GiB bbolt, writeAdmission saturated
(~166–177 attempted writes/min vs ~94–108/min commit capacity), the
:11027 listen backlog filled (Send-Q 220/220), and every `/v1/add`
timed out or 503'd. Fixes applied there: emergency compaction
104.5 GB -> 4.9 GB, memory envelope raise (GOMEMLIMIT 1500->2600MiB,
cgroup 2048->3072M, PR #489), watchdog probe-gap remediation.

## Verification / fix applied

- `systemctl --user start ada-spend-ledger.service` on idc03 at
  17:27 ICT -> `Result=success`, rc=0, 2s; journal shows
  `published ada-cms-pages/spend-ledger + report/spend-2026-12-29`.
- No repo change required; the corrective fix (mddb-cms compaction +
  memory envelope) was applied by the incident card's dispatch.
- Full diagnosis posted to card comms.

## Residual (not blocking)

- The job-run wrapper still logs `mddb_error: HTTP 404` on its own
  run-ledger emit for this job — cosmetic, pre-dates the incident,
  does not affect service rc.
- Optional hardening (not done): retry/backoff in `spend-ledger.py`
  `_post()` would smooth over brief MDDB blips but would not have
  survived a multi-hour wedge; left as-is.

spec_coverage:
  - item: "Inspect systemd journal via journalctl --user -u ada-spend-ledger.service on idc03"
    status: done
    note: "journal rotated for 12-27; used job-runs.jsonl + retained journal 12-28/29 — same signature confirmed"
  - item: "Cross-reference CMS timer-timeline-idc03"
    status: done
    note: "timeline is generated from the same job-runs.jsonl ledger; per-run rows quoted in card comms"
  - item: "Root-cause diagnosis of the exit-code failure posted to card comments"
    status: done
    note: "posted 2026-12-29 ~17:35 ICT — mddb-cms publish-path failure during bank wedge"
  - item: "Any corrective fix applied"
    status: done
    note: "fix already live via mddb-cms-wedge card (compaction + memory envelope PR #489); verified service green by manual run"

lessons:
  - "timer-alert exit-code on a publisher job: check WHERE it failed (publish vs compute) — spend-ledger's only remote dependency is mddb-cms :11027 /v1/add; correlate failures with known MDDB incidents before touching the script."
  - "job-runs.jsonl survives journal rotation — when journalctl --since misses the cited window, grep job-runs.jsonl for job_id to reconstruct run history."
  - "mddb-cms wedge signature: 100+ second hangs then TimeoutError, or fast HTTP 503 when backlog is full — both map to writeAdmission saturation on the bloated bbolt bank."
