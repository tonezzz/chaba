# dispatch outcome — remainder-of-ops-report-distill-flaky-mdbl-timeouts-spec-gap-spec-gap (pass 3)

Third remainder pass on the same 3 time-gated DONE-WHEN items. Verified
live state, added the one piece of hardening still available, and
re-declared the items honestly not-done — they cannot advance until the
next scheduled run.

## Live state verified this pass (~12:05–12:15 +07)

- `report-distill.timer` on idc03: **active**, next fire
  **Mon 2026-12-21 04:03 +07** (~16h out). `report-distill.service`
  shows `failed` (the 11:18 timeout kill — expected).
- job-runs.jsonl (idc03): only two runs today — 10:34 rc=2 (6.5min,
  during the :11027 wedge) and 11:18 manual timeout at 30m. No run since.
- MDDB planes all healthy: :11023 200/0.46s, :11026 200/0.44s,
  **:11027 200/0.60s** — but `writeAdmission` still saturated:
  `inflight 16/16`, `refused` climbing ~2/s (5398→5599 over ~60s).
  The post-writegate-deploy write herd is **still draining**.
- Digest pages still stale: spot-checked `ada-cms-pages` — domain
  `*-digest` pages all carry `meta.updated` 2026-12-18T05:06Z (last
  full green). Consistent with no successful run since.
- The 32 `cms-auto-*-digest` review cards confirmed still in `review`
  (local card files; matches pass-2 count).

## What changed this pass

- **`timeout: 30m → 60m`** for `report-distill` in
  `docs/ssot/infrastructure/ssot.jobs.yml`, re-rendered
  `systemd/generated/idc03/report-distill.service`
  (`TimeoutStartSec=3600`). Rationale: the 11:18 run was killed at
  exactly 30m mid-work during herd drain; a timeout kill is a
  non-green run that re-stales all ~30 pages. 60m gives drain nights
  headroom; `OnFailure=ada-report-fail@` alerting unchanged, so a
  genuinely hung run still pages — just later.
- Trail doc: `docs/ssot/jobs/ada/2026-12-20-report-distill-timeout-60m.yml`.
- Commit `474cf61ff3e` on `dispatch/20261220-120744-remainder-of-ops-report-distil`.

Note: the live idc03 unit still has `TimeoutStartSec=1800` until the
next jobs-units-converge / manual install — declared-vs-installed
drift is expected; dispatch rules say no deploy. The 04:03 run
therefore still has the 30m ceiling unless converge lands first.

## What is NOT done (all still time-gated)

- **3-green streak: 0/3.** First real chance remains
  **2026-12-21 04:03 +07**. If the write herd is still saturated at
  04:03 AND the live unit is still 30m, the run may time out again —
  the ssot timeout bump only helps once the unit is re-installed.
  Recommend whoever picks up the next remainder check the live unit's
  TimeoutStartSec on idc03 before 04:03 (or install the rendered unit).
- **cms-auto-* filing rate → zero:** unmeasurable until a green run
  refreshes pages; no new digest review cards observed since the
  12-20 batch.
- **Closing the 32 `cms-auto-*-digest` review cards:** correctly left
  open — pages verified still stale (meta.updated 12-18). Close via
  board-api `/action do=close` only AFTER a green run lands fresh
  pages, per spec.

## Process note for the sweep

This is the **4th dispatch** on effectively the same gate (per primer
pitfall). The remainder will keep auto-carding every pass until
2026-12-21 ~05:00+07. Consider having merge-sweep/kanban-act hold
re-dispatch of this spec-gap until after the 04:03 run + a drain
check — each pass currently costs a con01 slot for ~1h of verification
only. Flagged on the card comms.

## spec_coverage

```yaml
spec_coverage:
  - item: "DONE-WHEN: 7 consecutive daily rc=0 (or 3 green after move)"
    status: not-done
    note: "0/3. Verified: timer armed idc03 04:03, MDDB planes healthy but :11027 writeAdmission still saturated (inflight 16/16, refused climbing). Hardened: timeout 30m->60m committed+rendered (474cf61ff3e); live unit needs converge/install before it takes effect. Next chance 2026-12-21 04:03 +07."
  - item: "cms-auto-* card filing rate drops to zero"
    status: not-done
    note: "Unmeasurable until digest pages refresh green; pages verified still at meta.updated 2026-12-18. No new digest cards filed since the 12-20 batch (weak positive signal only)."
  - item: "Close ~30 cms-auto-*-digest 2026-12-20 review cards as duplicates once rerun lands fresh pages"
    status: not-done
    note: "32 review cards confirmed still open; pages still stale (verified via ada-cms-pages meta.updated). Premature to close — spec gates on fresh pages."
  - item: "(context, already done) host move con01->idc03 + retry-with-backoff + ssot.jobs.yml note"
    status: done
    note: "79780e41489 on master; idc03 timer armed; con01 unit retired (pass 1)."
  - item: "(context, already done) mddb-cms :11027 writegate deploy"
    status: done
    note: "Executed pass 2 per Tony's approval; health 200/4.5ms; herd still draining at 12:10 (refused >5.5k)."
```

## Commits

- `474cf61ff3e` — report-distill timeout 30m->60m (ssot.jobs.yml +
  rendered idc03 service + trail doc)

## How to verify

- `grep TimeoutStartSec systemd/generated/idc03/report-distill.service` -> 3600
- `ssh idc03 'systemctl --user list-timers report-distill.timer'` -> next 2026-12-21 04:03
- `curl http://idc03.taila0626a.ts.net:11027/v1/health` -> writeAdmission.inflight/refused
- After the run: `ssh idc03 'grep report-distill ~/var/chaba/reports/job-runs.jsonl | tail -3'` -> rc=0

lessons:
- writeAdmission.refused climbing ~2/s with inflight pinned at 16 means the post-restart write herd is still draining — a manual report-distill rerun during this window will just burn 30-60m and time out; check the counter trend before triggering.
- job timeout bumps in ssot.jobs.yml only take effect on the live host after jobs-units-converge/--install — a dispatch that can't deploy leaves declared-vs-installed drift; the next remainder pass should verify the live unit's TimeoutStartSec before the 04:03 fire.
- ada-cms-pages /v1/search with empty query returns docs unordered/paginated — spot-check freshness via meta.updated on known keys rather than expecting exhaustive listing.
