# Dispatch outcome — netdata-unresolved-alerts triage (2026-12-08)

## What was done

Read the source digest mail (gmail msg `1a24aa31e0772081`, "Netdata alert
digest (1577 mails, Aug 10 - Nov 30)") via `scripts/gmail.py` on idc03, then
re-verified every one of the 22 "LAST STATE UNRESOLVED" pairs against live
state: per-host netdata API (`http://<host>:19999/api/v1/data`, 5-min averages)
plus ssh `free -m` / `swapon` / `/var/run/reboot-required` / `ps aux`.
con01 has no direct key from mn01 — reached via ssh-hop through idc03.

## Result

- **8 pairs stale/resolved** — con01 CPU (~36% busy, load 4/16) and reboot
  flag (absent), tony-dell + tony-omen load (well under 2x CPU), idc03 +
  tony-dell disk / (53%/34% avail), mn01 memory + RAM>90% (~68% used),
  tony-macbook reboot flag (absent, swap.img empty).
- **10 pairs live, all already covered by existing cards** — idc03 CPU ~99%
  busy + swap 73% (`idc03-cpu-saturation-starves-batch-fleet` doing),
  idc02 swap ~99.9% zram + CPU ~95% (`idc02-memory-swap-pressure-investigation`
  review), tony-dell swap 98.4% chronic (`tony-dell-memory-pressure-swap-
  exhaustion` done but condition persists), tony-omen swap-thrash flapping
  3–21 MB/s correlated with llama-server inference bursts.
- **4 pairs are Netdata Cloud meta mails** (trial/billing/misconfigured-alerts
  notices) — no host action.
- **New finding:** `/var/run/reboot-required` pending on mn01, idc02, idc03
  (linux-image-6.8.0-151). Reboots are gated — raised a board `/request` on
  the card for a maintenance window rather than rebooting prod/dispatch hosts
  unattended.

Netdata Cloud mail did NOT stop ~Nov 30 as the brief assumed — transition
mails are still arriving today (2026-12-08) for idc02/idc03/tony-omen, so
"unresolved" means "no Resolved mail in window", not "alert cleared".

## Deliverables

- `docs/ssot/jobs/monitoring/2026-12-08-netdata-unresolved-alerts-triage.yml`
  — full per-pair verdict table + verify commands.
- Card comms posted; reboot-window `/request` raised on `netdata-unresolved-alerts`.

## How to verify

```
curl -s 'http://<host>:19999/api/v1/data?chart=mem.swap&points=1&format=json&after=-300'
ssh <host> 'cat /var/run/reboot-required; free -m'
```

## lessons:

- Parent netdata API (`tony-omen:19999`) silently ignores `host=`/`context=`
  on `/api/v1/data` and returns parent data for every host — query children
  directly at `http://<host>:19999`.
- con01 is not ssh-reachable from mn01; hop through idc03
  (`ssh idc03 'ssh tony@100.72.146.39 ...'`).
- "Unresolved" in a netdata-mail digest ≠ live incident — alerts only email
  on transitions, so a never-resolved alert can still be flapping or stale;
  always re-check the metric before treating it as an incident.
- `/var/run/reboot-required` is the ground truth for the "requires reboot"
  alert — cheap to verify per host and it stays true until an actual reboot.
