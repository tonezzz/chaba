# Dispatch outcome — timer-alert-idc03-chaba-archive-digest

Task: investigate why `chaba-archive-digest.service` (user unit, idc03,
weekly Sun 05:12) failed `exit-code` on its 2026-12-27 05:12 run.
Host idc03, repo chaba. Investigation-only spec — no infra changes made.

## Root cause (verified)

`archive-digest.py` renders **all** kanban cards archived in the last 7
days into a single HTML body and upserts it as WP lesson
`kanban-shipped-digest` via `lesson-add.py` -> board-api `/lesson` ->
`publication.validate_event`, which raises PubError -> HTTP 400 for
`kind=lesson` bodies over `DOC_BODY_MAX = 200000`
(`scripts/board/publication.py:87,222-224`). The 12-27 run's window held
**1,106 archived cards -> 234,765 chars** -> 400 -> `lesson-add` rc=1 ->
service `exit-code`.

**Trigger:** commit `aecdabfaeae` (2026-12-25 19:42) fixed archive-done
aging (key on done-transition comm, not producer-stamped `updated`). The
unblocked daily sweep flushed the backlog — **718 cards stamped
updated=2026-12-25** vs a normal 20-90/day — all inside the digest's
rolling 7-day window. First weekly run after the flush (12-27 05:12) was
the first to cross the cap. Prior weeks: 12-13 = 61,170 chars (rc=0),
12-20 = 71,395 chars (rc=0).

**Not transient:** fails every run while 7d archive volume >~950 cards.
Re-runs 12-27 07:33, 12-28 07:57, 12-29 07:41 all rc=1; next timer
2027-01-03 05:13.

## Evidence

- `journalctl --user` on idc03 (12-29 07:41 re-run, retained):
  `lesson-add: board-api 400: {"error": "body exceeds 200000 chars for
  kind lesson"}` -> `digest: lesson-add failed` -> `status=1/FAILURE`.
- `job-runs.jsonl` on idc03: 12-27 05:12 rc=1 exit-code dur=12s;
  last success 12-20 rc=0 dur=172s.
- Rendered-size reconstruction on the served checkout
  (`~/CascadeProjects/chaba-tony-dell`, archive-digest.py unchanged since
  `79fa3af202b` 2026-12-25): 12-27 window = 234,765 chars > 200,000.
- Archive `updated` histogram: 12-25 = 718 (flush) vs 19-90 normal.
- CMS `timer-timeline-idc03` (MDDB ada-cms-pages): row
  `chaba-archive-digest` = `exit-code | 1` — corroborates (page is
  auto-regenerated; durable findings live elsewhere, below).

## Journal caveat

idc03 rebooted 2026-12-28 10:44; the user journal is volatile —
`journalctl --user --list-boots` shows only the current boot, so the
literal 12-27 05:12 entries are unrecoverable (no user-unit records in
the system journal either). The 12-27 failure is established by
job-runs.jsonl (identical rc=1/exit-code/12s signature) + the
journal-verified identical 12-29 re-run + deterministic size
reconstruction.

## Deliverables

- Card comms: full root-cause post on
  `timer-alert-idc03-chaba-archive-digest`.
- SSOT trail:
  `docs/ssot/jobs/ops/2026-12-29-chaba-archive-digest-idc03-exit-code.yml`.
- CMS report page: `rca-chaba-archive-digest-exit-code-idc03`
  (ada-cms-pages, via board-api /report create).
- Follow-up fix card: **OPS-3659**
  `fix-chaba-archive-digest-lesson-body-exc-89b8a4` (queued, spec'd,
  spec_verified + ansible stamped) — options A-D with recommendation:
  size-aware chunking into `kanban-shipped-digest` + `-pN` topics with
  stale-part cleanup.

## Not done / honest gaps

- `auto_done_when: job_green:chaba-archive-digest@idc03` cannot go green
  this dispatch — the fix is producer code (OPS-3659) and the next timer
  run is 2027-01-03. The card correctly stays open; the investigation
  spec itself is complete.
- The literal 12-27 journal is gone (reboot + volatile user journal) —
  documented above; no way to recover on-host.

## Verification

- Re-run on idc03: `ssh idc03 'journalctl --user -u
  chaba-archive-digest.service --since "2026-12-29"'` shows the 400.
- `ssh idc03 'grep chaba-archive-digest
  ~/var/chaba/reports/job-runs.jsonl'` shows the rc=1 run history.
- CMS: `POST /report {"query":"chaba-archive-digest rca"}` finds the page;
  MDDB `ada-cms-pages/rca-chaba-archive-digest-exit-code-idc03`.

spec_coverage:
  - item: "Inspect the journal using journalctl --user -u chaba-archive-digest.service on idc03"
    status: done
    note: "journal pulled on idc03; 12-27 entries unrecoverable (reboot 12-28 10:44, volatile user journal) — used retained 12-29 re-run journal + job-runs.jsonl + size reconstruction"
  - item: "cross-reference CMS timer-timeline-idc03"
    status: done
    note: "MDDB ada-cms-pages/timer-timeline-idc03 fetched; row shows exit-code|1, corroborates"
  - item: "Root cause of the exit-code failure is identified"
    status: done
    note: "lesson body 234,765 chars > DOC_BODY_MAX 200,000 -> board-api 400 -> rc=1; trigger = aecdabfaeae archive-done unblock -> 718-card flush on 12-25"
  - item: "documented in the card/CMS timeline"
    status: done
    note: "card comms root-cause post; SSOT trail docs/ssot/jobs/ops/2026-12-29-*.yml; CMS page rca-chaba-archive-digest-exit-code-idc03"
  - item: "without modifying or inventing unverified infrastructure"
    status: done
    note: "read-only investigation (journalctl, job-runs.jsonl, git log, MDDB reads, rendered-size dry computation); no units/config/code touched"

lessons:
  - "idc03 (and likely other hosts) keep only the CURRENT boot's user journal — after a reboot the alert-window journal is gone; job-runs.jsonl (~/. var/chaba/reports/) is the durable per-run record (rc, duration, invocation_id) and should be checked first for timer-alert RCAs."
  - "cms-report pages written by timer-timeline-update.py are regenerated wholesale every sweep — do NOT /report note-append findings to timer-timeline-* leaves; they get wiped. Use a dedicated report slug or card comms."
  - "archive-digest's rolling 7d `updated` window made it a victim of the archive-done unblock: fixing a producer's starvation can instantly overflow a downstream consumer's size cap — check consumers when unblocking backlog flushes."
  - "Prior dispatch attempts on this card died in the runner unit (exit=1, ~5s) before doing any work — a crashed dispatch is not a investigated-and-failed card; check card comms for actual findings before assuming."
