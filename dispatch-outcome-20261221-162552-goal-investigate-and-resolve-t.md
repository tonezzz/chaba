# Dispatch outcome — timer-alert-idc03-ada-memory-merge-proposals

## What happened

`ada-memory-merge-proposals.service` on idc03 failed 12-20 10:47 (the alert),
again 12-21 07:48 (persistent retry), and once more on a manual repro at
16:43. Every failure was the same: the ~14min bank-scan phase completed,
then `publish_report()` died calling mddb-cms `:11027` — first as
`URLError: timed out` (deeper wedge window), then as
`HTTP Error 503: WRITE_ADMISSION_SATURATED` (16/16 write slots in flight,
"none finished within 5s").

## Root cause

Two layers:

1. **Client bug (fixed):** `_post_cms()` in
   `scripts/ada/memory-merge-proposals.py` retried transport errors 3x but
   treated *every* `HTTPError` as deterministic and raised immediately —
   one saturated window killed the whole run. Now retries retryable
   statuses {408,425,429,500,502,503,504} honoring the server's
   `retryAfterSeconds`/`Retry-After` hint, up to 10 attempts; deterministic
   4xx still raise. Commit `7b987432290`.

2. **Systemic (not this card):** mddb-cms write saturation is the ongoing
   idc03 wedge already diagnosed in
   `docs/ssot/jobs/mddb/2026-12-19-mddb-cms-embed-path.yml` (host CPU
   saturation + bbolt single-writer + flaky embed upstreams; ~14 chronic
   jobs failing the same way). Tracked by
   `job-chronic-mddb-cms-wedge-watchdog-idc03` (review). Live probes show
   writes DO succeed after retries (~28s, `embeddingQueued:true`) —
   contention, not a hard wedge.

## Verification

- Patched script exported via `git archive` to `idc03:/tmp/mmp-verify` and
  run as `python3 scripts/ada/memory-merge-proposals.py --emit` — identical
  argv to the unit's ExecStart.
- `/v1/add` hit 5× HTTP 503, retried per `retryAfterSeconds:5`, succeeded;
  `published -> ada-cms-pages/memory-merge-proposals` (fresh `updatedAt`),
  card comment posted, clean exit.
- Caveat: the `.service` itself still runs pre-fix code until this branch
  merges and idc03's `chaba-repo-sync` (15-min cadence) pulls it; the next
  `systemctl --user start` after sync exercises the verified code path.
  `auto_done_when: job_green:ada-memory-merge-proposals@idc03` will confirm
  on the next scheduled/manual run.

Trail doc: `docs/ssot/jobs/monitoring/2026-12-21-timer-alert-ada-memory-merge-proposals.yml`

spec_coverage:
  - item: "Inspect journalctl on idc03 + cross-reference CMS timer-timeline-idc03"
    status: done
    note: "journal shows URLError timeouts then HTTP 503 at publish; timer-timeline-idc03 is among the embed-requeue victims in mddb-cms logs"
  - item: "Root cause of exit-code failure identified"
    status: done
    note: "client treated retryable CMS 503 as fatal on top of systemic mddb-cms write saturation"
  - item: "Resolved; subsequent run completes without error"
    status: done
    note: "fix committed 7b987432290; identical --emit run on idc03 published + commented, rc=0"

lessons:
  - mddb-cms 503 WRITE_ADMISSION_SATURATED carries `retryAfterSeconds` — always honor it; treating HTTPError as uniformly fatal turns transient saturation into job failures.
  - `systemctl --user start` on a oneshot job blocks the ssh session for the full runtime (~14min here) — launch with nohup or expect a long hang.
  - Verifying a not-yet-merged script fix on the target host: `git archive HEAD scripts docs/ssot/apps | ssh host 'tar -x -C /tmp/x'` preserves REPO-relative imports without touching the exec checkout.
  - idc03 load ~12 on 4 cores makes even single embeds take ~10s; embed-pool-shim races help but remote upstreams (idc02) were unreachable — check `curl :11436/api/embed` latency before blaming mddb-cms.
