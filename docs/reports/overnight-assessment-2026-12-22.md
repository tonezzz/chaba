# Overnight Assessment — 2026-12-22 (~19:50 +07)

## Executive summary

System is **healthy for tonight**. Board write door up, dispatch lanes claiming,
merge pipeline green via dedicated timer, disks <80%, backups scheduled overnight,
no active brake holds. Two known chronic items (merge-sweep timeout inside
board-janitor, GPU host at 99%/71°C) are monitored, not blocking.

## Verified state

| Area | State | Evidence |
|---|---|---|
| board-api (idc03) | ✅ up 3.2h, outboxes empty, no WP write fails | GET /health 200 |
| Dispatch queue | ✅ 7 queued, 5 claimed, 2 human_waiting | GET /queue |
| devin-lane | ✅ cap 3/3 inflight, no active brake | GET /devin-lane, /brake |
| merge-sweep (dedicated timer) | ✅ rc=0 every ~15min | journal merge-sweep.service |
| kanban-commit / board-render timers | ✅ firing (last <2min ago) | list-timers idc03 |
| Backups overnight | ✅ mddb 02:34, vault 03:00, secrets 03:01, restic 04:31 — heartbeats ok | /backup-heartbeat |
| Disk | ✅ idc03 72%, idc02 77%, dell 77%, mn01 37%, omen 54% | df |
| web-srv (idc02) | ✅ /apps/board2 200 in 59ms | curl |
| Failed units | ⚠ small chronic set, all oneshot last-run failures with live timers | systemctl --user --failed |

## Board2 rollout status (this session's work)

- `722b6f2` slim-poll + activity visuals — **live** on idc02 web-srv (ver ed2fe71ae689, slim+sig-gate confirmed in served HTML).
- `f3dda3b` bsig/csig/psig flash-killers — **live** (merged the idc03 hot-patch; uncommitted dup reverted on idc03).
- `3a85952` card-click popup modal — **pending propagation**: idc03 served checkout hasn't pulled it yet; lands on next kanban-commit pull + render + web-srv-sync (~18min cadence, next ~19:49+). No action needed.

## Issues found (non-blocking)

1. **board-janitor merge-sweep=timeout** — 64 timeouts vs 33 ok in 24h inside the janitor tick. The dedicated `merge-sweep.timer` (15min) succeeds rc=0, so merges still land; the janitor's inline run just double-fails. Chronic, worth a card if not already tracked.
2. **tony-omen GPU 99% util / 71°C / load ~7** — busy (expected overnight work), temp within spec but warm; watch if it stays pegged for days.
3. **193 unmerged origin dispatch/* branches** map to no in-scope card — merge-sweep leaves them alone; cruft accumulates, remote-branch-gc exists for this.
4. Review heap: 82 cards in review, 14 stale-review — known backlog, sweeps running.

## Failed units (all retry via live timers)

- idc03 (6): ada-scenario-smoke, board-janitor (see #1), gmail-mail-watch, gmail-netdata-hygiene, log-shipper, trade-api (masked)
- idc02 (2): log-shipper, log-shipper-severe
- tony-dell (5): aihub-credit-usage-sweep, log-shipper×2, set50-factsheet-collect, ollama-tailnet-fwd.socket
- mn01 (2): log-shipper-severe, xfce4-notifyd

## Awaiting Tony (no action needed tonight)

- 2 human_waiting queue items + 4 open card requests — decisions for morning.
- KNB-2976 board2 work — verify modal + chips after propagation tomorrow.

**Verdict: green for overnight.** Nothing requires intervention before morning.
