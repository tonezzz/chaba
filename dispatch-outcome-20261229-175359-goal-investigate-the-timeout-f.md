# Dispatch outcome — timer-alert-idc03-ada-memory-merge-proposals

## What was found

The `ada-memory-merge-proposals.service` failures on idc03 were downstream
of an `mddb-cms` (:11027) wedge/restart churn, not a defect in the
merge-proposals logic itself.

- **12-27 + 12-28 `result=timeout`:** the unit's `TimeoutStartSec=1200`
  was consumed by `_post_cms` retries against a saturated CMS. The
  12-28 journal shows `cms/get failed (timed out) — retrying` from
  07:40 until systemd SIGTERM at 07:53:03. In the same window mddb-cms
  logged 114 "handler finished after the HTTP write timeout" warnings
  (POST /v1/add handlers running 17–42min vs `writeTimeout=2m`), 11
  search-concurrency rejections (4/4), and 48 write-admission
  saturations (16/16); the wedge-watchdog's health+write canaries failed
  every ~2min all morning.
- **12-29 `result=exit-code`:** the scan completed cleanly (0 open
  proposals, pending=0, 16 banks, search_errors=0) but `publish_report`
  raced an mddb-cms restart — `cms/add` saw 503s/timeouts, then the
  commit-but-drop verify `/get` raised a bare `HTTP Error 404` at
  07:45:25 while the new container was still registering routes
  (ready 07:45:42; service exited 07:45:27).
- **Retry-budget math:** `_post_cms` allows 10 attempts with 60–120s
  per-attempt timeouts and ≤60s backoff — enough to exceed the 1200s
  unit budget on its own, turning a CMS outage into `result=timeout`.

## Result / verification

- CMS `timer-timeline-idc03` leaf confirmed the alert row
  (`ada-memory-merge-proposals | enabled | 12-29 07:45 | exit-code | 1`).
- Pre-run health: mddb-cms `/health` 200 ~1ms, `writeAdmission
  inflight=0/16`; wedge-watchdog `/health` + `/v1/add` canaries ok since
  ~16:39 (embed queue oscillates 0–400/4000 on Ollama 504s, non-blocking).
- **Manual `systemctl --user start ada-memory-merge-proposals.service`
  on idc03 at 17:58:45 +07 → finished 18:10:09, `Result=success`,
  `ExecMainStatus=0`, duration 684s.** job-runs.jsonl records
  `service_result=success, rc=0, emit.mddb="mddb 200"`; report
  `ada-cms-pages/memory-merge-proposals` published
  (2026-12-29T11:10:06Z, 0 open proposals, search_errors=2 lower-bound
  note from two dev-scratch vector-search 400s) and the card comment
  posted. Service state is resolved; `job_green` evidence exists.

## Deliverables

- Diagnosis doc:
  `docs/ssot/jobs/monitoring/2026-12-29-timer-alert-ada-memory-merge-proposals.yml`
- Follow-up card filed (queued): `MEM-3634`
  `ada-memory-merge-proposals-cms-publish-hardening` — bound CMS retry
  wall-time below TimeoutStartSec and make the commit-but-drop verify
  raise the original `/add` failure on 404/missing.
- This outcome doc.

## spec_coverage

- item: "Inspect the logs via `journalctl --user -u
  ada-memory-merge-proposals.service` on `idc03`"
  status: done
  note: "12-28 timeout journal + 12-29 exit-code traceback captured in
  the diagnosis doc."
- item: "Cross-reference CMS `timer-timeline-idc03`"
  status: done
  note: "ada-cms-pages/timer-timeline-idc03 row confirmed the
  exit-code alert before the manual run."
- item: "A documented diagnosis of the timeout cause attached to the
  card or resolved service state"
  status: done
  note: "diagnosis doc + card comms; service state resolved by manual
  run rc=0 (684s, publish + card comment verified)."

lessons:
- `ada-memory-merge-proposals` stdout is block-buffered under systemd —
  the proposal-scan summary only appears in the journal at process exit;
  stderr (`cms/* retrying`) is the live signal during a CMS wedge.
- `_post_cms`'s 10-attempt × (60–120s timeout + ≤60s backoff) budget can
  exceed the unit's 1200s TimeoutStartSec by itself — CMS outages
  surface as `result=timeout`, not a legible exit-code.
- During mddb-cms restarts `/v1/*` routes 404 until 'Server
  initialization complete' (~45–60s) while `/health` already 200s —
  clients must treat post-/add-verify 404 as 'publish unconfirmed',
  not a missing doc.
- mddb-cms wedge-watchdog restarts are budgeted (cooldown + daily cap +
  warmup grace); check `~/.local/state/mddb-cms-wedge-watchdog/state.json`
  and systemd auto-restart lines before attributing every restart to it.
