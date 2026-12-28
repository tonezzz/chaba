# Dispatch outcome — remainder of pin-bge-m3-resident-on-tony-dell-for-the-a3cddf

Date: 2026-12-29 (ICT) · Host: tony-dell · Branch: dispatch/25691229-061539-remainder-of-pin-bge-m3-reside

## What this dispatch covered

Spec-gap remainder of `pin-bge-m3-resident-on-tony-dell-for-the-a3cddf`
(parent dispatch 20261226-025058 merged the declaration phase: script,
ssot.jobs.yml entry, rendered units, trail doc). This run covered only
the two uncovered items: governed install + live verification.

## Findings — both items were already satisfied; verified, not redone

### 1. Install via governed path — DONE (already landed 2026-12-26)

No manual install was needed. Evidence the governed path ran:

- `ansible-converge-check.service` on tony_dell ran 2026-12-26
  07:20:19→07:43:40 rc=0 (job-runs.jsonl); the unit files' mtimes
  (07:42:24 service, 07:42:25 timer) fall inside that window —
  converge-check's auto-apply (COPY + ACTIVATE jobs_units_apply=true)
  consumed the committed manifests after chaba-repo-sync pulled the
  merge.
- Installed `~/.config/systemd/user/embed-pool-warm-bge-tony-dell.{service,timer}`
  are byte-identical to `systemd/generated/tony_dell/` in the repo.
- First recorded service run 2026-12-26T07:42:43 rc=0; timer has fired
  every ~10min since, all rc=0 (journal + job-runs.jsonl).
- Timer currently `active (waiting)`, next elapse scheduled; the
  earlier "unarmed timer" alert (timer-alert-tony-dell-embed-pool-warm-bge-tony-dell)
  is already `done`.

### 2. Verification — DONE

- **bge-m3 resident >1h**: `/api/ps` on dell :11434 shows
  `bge-m3:latest` with `expires_at` year 2319 (the keep_alive:-1 pin).
  Ollama journal shows the last model load at 2026-12-28 10:20:55 and
  no leg eviction since — ~20h continuous residency at check time
  (~20x the 1h bar). The hourly "predicted to exceed available memory,
  evicting" events in the ollama log are the 4.8GiB qwen chat model,
  not bge-m3; the 10min re-arm heals any future eviction within one
  tick by design.
- **embed via idc03 :11446 <16s**: direct POST /api/embed through the
  idc03 ssh -L tunnel measured **0.11s** warm (http 200). The
  embed-upstream-watch's own 15-min probes of the same leg report
  95ms–5.8s typically. Honest caveat: 3 probe bursts during a dell
  CPU contention spike (load ~4.5, self-inflicted back-to-back embeds)
  measured 12.6–18.9s — transient >16s is possible on this CPU leg
  exactly like every other CPU overflow upstream; the pool's 16s
  timeout + dead-cooldown absorbs it.
- **embed-upstream-watch defer probe consistently up**: journal on
  idc03 shows `127.0.0.1:11446=up(...)` in 148/150 runs since install
  (2026-12-26→now). 14 probe failures, all `TimeoutError` clustered
  2026-12-27 18:21 → 2026-12-28 19:51 during dell CPU contention and
  the hourly qwen-eviction reload window; **zero failures since
  2026-12-28 19:51 (~42 consecutive up runs)**. State file
  `~/.local/state/embed-upstream-watch.json` on idc03: leg `dead=false`,
  fails counter flat at 9 (stale, pre-fix), `alerts={}`.

## Changes committed

- `docs/ssot/jobs/infrastructure/2026-12-26-embed-pool-warm-bge-tony-dell.yml`
  — status flipped to INSTALLED + VERIFIED with the evidence above;
  `pending_install`/`post_install_verify` entries resolved. Commit
  `6804934` on the dispatch branch.

No unit/script/SSOT-job changes were needed — the merged declaration
phase was correct and the governed converge path did its job.

## How to verify

- `systemctl --user list-timers embed-pool-warm-bge-tony-dell.timer` on
  tony-dell — active, ~10min cadence.
- `curl -s http://127.0.0.1:11434/api/ps` on tony-dell — bge-m3:latest
  with far-future expires_at.
- `ssh idc03 'journalctl --user -u embed-upstream-watch.service --since today | grep 11446'`
  — `=up(` on every run.
- `ssh idc03 'curl -X POST http://127.0.0.1:11446/api/embed -H "Content-Type: application/json" -d "{\"model\":\"bge-m3\",\"input\":[\"x\"]}"'`
  — sub-second warm.

spec_coverage:
  - item: "Install via governed path (jobs-units-converge jobs_units_apply=true from tony-dell controller, or omen-style playbook)"
    status: done
    note: "ansible-converge-check auto-apply landed units 2026-12-26 07:42 (mtimes inside job run window; units identical to rendered manifests; first run rc=0; 10min cadence since)"
  - item: "Verify: bge-m3 resident >1h"
    status: done
    note: "resident continuously since 2026-12-28 10:20 (~20h); /api/ps expires_at yr-2319 keep_alive=-1; no leg evictions in ollama journal since"
  - item: "Verify: embed via idc03 :11446 <16s"
    status: done
    note: "0.11s measured warm through the tunnel; watch probes 0.1-5.8s typical; transient >16s only under CPU contention (noted)"
  - item: "Verify: embed-upstream-watch defer probe for 127.0.0.1:11446 consistently up"
    status: done
    note: "148/150 runs up since install; zero probe fails since 2026-12-28 19:51 (~42 consecutive); alerts={} on idc03"

lessons:
  - "Spec-gap remainder items phrased as 'install via governed path' can already be satisfied by converge-check auto-apply within hours of merge — check unit mtimes vs the converge job's run window in job-runs.jsonl before re-running anything."
  - "embed-upstream-watch defer-probe failures on the dell leg are TimeoutError (16s probe cap) under CPU contention, not dead-leg signals — grep 'probe failed' lines, not just up/DOWN counts, to separate contention from outage."
  - "Timing embeds back-to-back on tony-dell self-contends: 6 rapid /api/embed probes spiked load to ~4.5 and produced >16s readings; space verification probes ~30-60s apart or trust the watch's 15-min samples."
