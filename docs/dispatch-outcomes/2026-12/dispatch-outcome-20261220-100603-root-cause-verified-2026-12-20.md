# dispatch outcome — ops-report-distill-flaky-mdbl-timeouts

## What changed

Implemented fix option (b) — co-locate `report-distill` with the MDDB
leader — plus option (a) retry-with-backoff as belt-and-suspenders
(effective option c; the card recommended (b) and allowed (c)).

- `docs/ssot/infrastructure/ssot.jobs.yml` — `report-distill` host
  `con01` -> `idc03`, 04:00 slot and 30m timeout unchanged; note
  records the move rationale and the con01 unit retirement requirement.
- `systemd/generated/idc03/report-distill.{service,timer}` — rendered
  via `scripts/render-jobs.py` (job-emit now `--host idc03`);
  stale `systemd/generated/con01/report-distill.*` removed (render does
  not prune orphans — deleted by hand, shows as a rename in git).
- `docs/ssot/generated/jobs.{con01,idc03}.yml` — regenerated via
  `scripts/render-jobs-catalog.py`.
- `scripts/ada/report-distill.py` — `_post()` gained retry-with-backoff
  (`HTTP_RETRIES=3`, linear 5s/10s backoff). All endpoints used
  (search/get/add-by-key) are upserts so retry is safe; verified live:
  conn-refused path retries 3x in 15s then raises.
- `docs/ssot/apps/ssot.apps.ada-cms-reports.yml` — `distill_jobs.host`
  updated idc02 -> idc03 (was already stale).
- Trail doc: `docs/ssot/jobs/ada/2026-12-20-report-distill-host-move-idc03.yml`.

Commit: `79780e41489` on `dispatch/20261220-100603-root-cause-verified-2026-12-20`.

## Verification performed

- `python3 -m py_compile scripts/ada/report-distill.py` — OK.
- `python3 scripts/render-jobs.py --check` — OK, 558 jobs / 8 hosts;
  full render + catalog regen clean, no drift left.
- **Live reproduction on con01** (this session runs on con01):
  `report-distill.py --dry-run` reproduced the exact production failure
  — `cannot scan ada-cms-pages: timed out` even with retries; a
  `limit=1` search on `ada-cms-pages` timed out at 90s while
  `:11023/v1/health` answered in 0.44s.
- **New evidence — :11027 is wedged right now**: at ~10:10+07
  `http://100.102.134.91:11027/v1/health` accepts TCP (0.19s connect)
  but never answers HTTP (8-90s timeouts on `/`, `/health`,
  `/v1/health`); `:11023` healthy. Consistent with the known mddb-cms
  CPU-saturation wedge (trail doc
  `docs/ssot/jobs/mddb/2026-12-19-mddb-cms-embed-path.yml`, follow-up
  card `mddb-fork-cms-write-path-backpressure`). idc03 itself is fine —
  board-api :10000 healthy (uptime ~14min at check time).
- `ada-report-fail@.service` OnFailure receiver already exists on
  idc03 (kanban-sync, tool-surfaces-drift-check use it).
- idc03 exec checkout `~/CascadeProjects/chaba` is synced by
  `chaba-repo-sync.timer` (15-min cadence), so the script update lands
  automatically after merge; `%h/CascadeProjects/chaba` is the exec
  checkout per the role map.

## What is NOT done (needs merge + time)

- Unit install on idc03 and disable/removal on con01 — happens via
  jobs-units-converge after merge; dispatch close-out does not install
  units. Verify `systemctl --user list-timers report-distill` on both
  hosts after converge.
- DONE-WHEN green streak (7 consecutive rc=0, or 3 after the move) —
  requires the merged unit to fire nightly; cannot be produced in-session.
- cms-auto-*-digest card filing rate -> zero — same dependency.
- Closing the ~30 cms-auto-*-digest review cards from 2026-12-20 as
  duplicates — should happen once the rerun lands fresh pages (they are
  symptoms of this one bug).

## spec_coverage

```yaml
spec_coverage:
  - item: "Root cause verified (con01->idc03 MDDB timeouts on heavy scans/writes)"
    status: done
    note: "Reproduced live from con01: dry-run hit 'cannot scan ada-cms-pages: timed out'; limit=1 search >90s vs :11023 health 0.44s."
  - item: "Fix option (b): move job to idc03 in ssot.jobs.yml, keep 04:00 slot"
    status: done
    note: "host: idc03, on_calendar unchanged; units + catalog regenerated; stale con01 units removed. Install pending merge (job-card gate)."
  - item: "Fix option (a): raise timeout / retry-with-backoff for scan+registry calls"
    status: done
    note: "Implemented as _post retry x3 linear backoff (chose effective option c); per-call timeout values left at 60/120s."
  - item: "DONE-WHEN: 7 consecutive daily rc=0 (or 3 green after move)"
    status: not-done
    note: "Requires merged unit installed on idc03 + nightly fires; out of session scope. First eligible run is next 04:00 +07 after converge."
  - item: "cms-auto-* card filing rate drops to zero"
    status: not-done
    note: "Same dependency — digests must refresh green first. NOTE: :11027 is wedged as of ~10:15+07 today; if the wedge persists the next run may still fail regardless of host — watch job-runs.jsonl."
  - item: "note in ssot.jobs.yml updated"
    status: done
    note: "report-distill note records move, rationale, and con01 retirement requirement."
  - item: "Close ~30 cms-auto-*-digest 2026-12-20 review cards as duplicates once rerun lands fresh pages"
    status: not-done
    note: "Pages not yet refreshed; closing now would be premature — leave for post-green sweep or card it."
```

## Follow-ups worth carding (not filed — board already covers the wedge)

- The live :11027 wedge right now is the known mddb-cms saturation
  issue already tracked by `mddb-fork-cms-write-path-backpressure`
  (review) — no new card needed; noted on this card's comms.
- Optional: a sweep card to bulk-close the 2026-12-20 cms-auto-*-digest
  review cards after the first green idc03 run.

lessons:
- render-jobs.py writes units but never deletes orphans — host moves need a manual `git rm` of the old host's generated pair or jobs-render-drift flags drift.
- ssot.jobs.yml `note:` is a YAML plain scalar — `: ` inside the text breaks the manifest parse; use `—` or quote.
- MDDB :11027 (mddb-cms) wedges are a recurring idc03 CPU-saturation event (see 2026-12-19 trail doc) — a "job moved to idc03" fix reduces WAN latency but cannot fix server-side saturation; check /v1/health on BOTH planes before attributing failures to the network.
- con01->idc03 tailscale path showed ~196ms RTT via DERP relay at check time — tailnet "locality" assumptions need a `tailscale ping` before trusting them.
