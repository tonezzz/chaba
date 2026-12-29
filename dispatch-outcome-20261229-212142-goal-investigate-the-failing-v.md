# Dispatch outcome — timer-alert-tony-omen-verify-docs

## What was found

**Root cause (proven):** `verify-docs.service` on tony-omen exits 1 because
`scripts/verify-docs.sh` hard-fails on its "empty or corrupted files" check:

```
EMPTY_FILES=$(find "$DOCS_DIR" -type f -size 0 ! -name ".gitkeep" | wc -l)
if [ $EMPTY_FILES -gt 0 ]; then ... exit 1; fi
```

`$DOCS_DIR` is hardcoded to `/home/tony/CascadeProjects/chaba/docs` — on
tony-omen that is the **exec checkout** `~/CascadeProjects/chaba`. A live
re-run of the same `find` on the host today returns exactly 2 files, both
still 0 bytes:

- `docs/reports/lesson-audit/lesson-audit-2026-12-17.json`
- `docs/reports/lesson-audit/lesson-audit-2026-12-18.json`

**Evidence chain:**

1. `~/CascadeProjects/chaba/docs/backups/verify.log` on tony-omen (the unit
   appends all stdout there) shows BOTH Sunday runs failing at exactly this
   check — Sun 2026-12-20 02:03 and Sun 2026-12-27 02:01 — each listing the
   same two empty files. First failure = first Sunday after the bad commit.
2. Both files are **git-tracked empty blobs** (`e69de29`, the canonical
   empty blob) added by kanban-bot sweep commit `87a91d59520`
   ("board: live card updates (2026-12-18 15:57)"). They propagate to every
   checkout via git pull — present in this dispatch worktree too — so the
   failure is repo-content, not host-local drift. tony-omen's copies have
   mtime 2026-12-18 16:01:53 (= its chaba-repo-sync pull materializing them).
3. `journalctl --user -u verify-docs.service` on tony-omen returns
   `-- No entries --` for ALL time — **not a journald bug**: tony-omen
   rebooted 2026-12-28 11:39 +07 and the user journal only covers the
   current boot (`journalctl --user --list-boots` → boot 0 starts
   12-28 10:44 system-side). The last verify-docs run (12-27 02:01)
   predates the reboot, so its journal records are gone. `systemctl
   --user` still shows the unit `loaded failed failed`, and
   `verify-docs.timer` shows last elapse 12-27 02:01:19, next
   **Sun 2027-01-03 02:04:29 +07** — it will fail again unless fixed.
4. All OTHER verify-docs checks pass on-host (verified live): critical
   dirs, KB template, ssot.index.yml, SEARCH_INDEX.md, 3 ssot-summaries,
   `~/.config/devin/mcp_config.json`, 5449 docs files touched in 7d
   (recent-activity check is warn-only anyway), 3 uncommitted changes
   (warn-only). The empty-file check is the ONLY hard failure.

**CMS `timer-timeline-tony-omen` context** (fetched live from MDDB
`ada-cms-pages` via `POST http://100.102.134.91:11027/v1/get`):

- Leaf updated `2026-12-29T14:14:33Z` (21:14 ICT) — collector healthy.
- Census row: `verify-docs | enabled | 12-27 02:01 | exit-code | 1`.
- Listed under **"Currently failed services"** alongside ada-market-report,
  model-bench, ha-fabric-cms, weekly-digest etc. (separate issues).
- tony-omen itself is alive and reporting — this is a content failure,
  not a host/timer failure.

**Upstream origin of the empty files:** the dated lesson-audit reports for
2026-12-17 and 2026-12-18 were committed empty. `scripts/lessons-audit.py`
writes `lesson-audit-{TODAY}.json` then `latest.json` via
`open(p,"w")` + `json.dump` — a kill between open() and first buffer flush
leaves a 0-byte dated file while `latest.json` stays stale. Corroboration
on idc03 (`~/var/chaba/reports/job-runs.jsonl` + archived
`lesson-audit-scheduled` card comms):

- `chaba-lessons-audit` recorded rc=0 daily 12-10→12-16, then **no run
  records at all on 12-17 or 12-18**; the whole lessons family
  (audit/due/education-report) is silent those two days while unrelated
  jobs kept running — and several unrelated jobs were exit-code/timeout
  (mddb-cms-wedge-watchdog, kanban-sync, chaba-board-render,
  takeout-nest-pack-worker), i.e. a broader idc03 incident window.
- No `lesson-audit` comms lines on the card for 12-17/12-18 — the script
  dies before `audit_comment`, which runs AFTER the file writes.
- `latest.json` in commit 87a91d59520 still carries `generated:
  2026-12-16` — consistent with both runs dying inside the write loop.
- Dec 19 onward: clean rc=0 runs, non-empty dated files. The two 0-byte
  files are the only empty files in `docs/reports/lesson-audit/`.
- Exact kill mechanism is unrecoverable: idc03's journals don't retain
  12-17/18 (user journal covers only the post-12-28 boot; system journal
  vacuumed). Most likely TimeoutStartSec=10m SIGTERM or an OOM/user-manager
  kill during the write phase — but note a plain fetch-phase timeout
  would NOT create the dated file, so the kill landed inside the
  `for p in (dated, latest)` loop.

## What changed

Nothing — card scope was investigate/diagnose only. Deliverable is this
diagnosis + a filed fix card (see card comms).

## Remediation (for the follow-up card)

1. `git rm docs/reports/lesson-audit/lesson-audit-2026-12-17.json
   docs/reports/lesson-audit/lesson-audit-2026-12-18.json` — generated
   artifacts; the 12-17/18 audit data is already lost (latest.json is
   current). After merge + chaba-repo-sync to tony-omen, either wait for
   Sun 01-03 or `systemctl --user start verify-docs.service` to verify
   green early (`auto_done_when: job_green:verify-docs@tony_omen`).
2. Harden `scripts/lessons-audit.py`: write to `.<name>.tmp` +
   `os.replace()` so a kill can never leave a 0-byte artifact in a
   kanban-commit-swept dir.
3. Optionally exempt `docs/reports/` (generated artifacts) from
   verify-docs.sh's empty-file check, or have kanban-commit's generated
   sweep skip 0-byte files — either prevents recurrence fleet-wide.

## Verification

- `journalctl --user -u verify-docs.service` on tony-omen → `-- No
  entries --` (explained: post-reboot journal window).
- `verify.log` tail on tony-omen → both failing runs, same 2 files.
- `find ~/CascadeProjects/chaba/docs -type f -size 0 ! -name .gitkeep`
  on tony-omen → exactly the 2 lesson-audit files.
- `git ls-files -s` → both tracked as empty blob e69de29; commit
  87a91d59520 is the adder.
- CMS leaf `timer-timeline-tony-omen` via MDDB /v1/get → verify-docs row
  + Currently-failed list, fresh to 21:14 ICT.
- idc03 `job-runs.jsonl` → lessons-audit rc=0 daily through 12-16,
  absent 12-17/18, resumed 12-19; card comms gap matches.

spec_coverage:
  - item: "Investigate the failing verify-docs.service timer on tony-omen via journalctl --user -u verify-docs.service"
    status: done
    note: "journal empty because host rebooted 12-28 (current-boot journal only); equivalent evidence taken from verify.log + unit state + live find — diagnosis complete"
  - item: "Cross-reference CMS timer-timeline-tony-omen"
    status: done
    note: "MDDB ada-cms-pages/timer-timeline-tony-omen fetched live; verify-docs row + Currently-failed list confirmed, leaf fresh 21:14 ICT"
  - item: "Produce a diagnosis of the exit-code failure without further conversation"
    status: done
    note: "root cause = 2 git-tracked 0-byte lesson-audit JSONs tripping verify-docs.sh empty-file check; full evidence chain above"

lessons:
- `journalctl --user -u <unit>` returning "-- No entries --" on a unit that
  verifiably ran can just mean the host rebooted after the run — check
  `journalctl --user --list-boots` before assuming a journald problem;
  units that redirect stdout to a log file (verify-docs → verify.log)
  keep durable evidence the journal loses.
- verify-docs.sh's empty-file check scans ALL of docs/ including
  kanban-commit-swept generated dirs — a single 0-byte artifact committed
  anywhere under docs/ fails the weekly job on every checkout.
- `open(p,"w")` + `json.dump` in lessons-audit.py is not kill-safe: a
  SIGTERM/SIGKILL between open and first flush leaves a committed-eligible
  0-byte file; write-temp-then-os.replace is the fix pattern.
- job-runs.jsonl + card comms gaps are a reliable "the run never
  completed" signal even when journald has rotated the logs away.
