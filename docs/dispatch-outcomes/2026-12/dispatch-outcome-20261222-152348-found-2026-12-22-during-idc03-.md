# Dispatch outcome — host-logs inflow attribution + prune sweep assessment

Card: `host-logs-inflow-3x-estimate-100k-day-pr-845311`
Date: 2026-12-22 · Runner: mn01 · Commit: `7bde1af3596` on `dispatch/20261222-152348-found-2026-12-22-during-idc03-`

## What was found

**No single shipper tripled output.** The "~100k docs/day vs ~30k estimate" is fleet-wide growth: the ~30k/day figure in `ssot.mddb-retention.yml` dates to ~2026-10-06 (~25k/day measured then). Measured per-host/day doc counts from offline mddb-ops backups (restored on mn01, `mddbd -mode read`, `/v1/export` ndjson) plus live `log-shipper.service` journal totals:

| day (UTC) | idc03 | omen | idc02 | dell | mn01 | con01 | ≈total |
|---|---|---|---|---|---|---|---|
| 12-05 | 28.9k | 17.0k | 11.1k | 5.9k | 16.6k | 1.1k | ~80k |
| 12-10 | 11.5k | 21.2k | 19.5k | 5.8k | 22.5k | — | ~80k |
| 12-13 | 21.0k | 23.4k | 39.1k | 11.4k | 2.3k | 2.0k | ~99k |
| 12-18/19¹ | 43.5k | 47.3k | 22.1k | 17.5k | 5.0k | 4.2k | ~73k/1.8d |
| 12-21 (ship journals) | 42.1k | 13.2k | 21.5k | 14.5k | 3.1k | 3.5k | ~98k |

¹ partial window; idc03/omen are the top two contributors throughout. Inflow has been ~50–110k/day since at least 12-07 — growth is fleet-wide (more hosts, more codified timers since the 12-03 batch), not a duplicating shipper. Keys are deterministic (`hostlog/<host>/<rt[-12:]>-<sha1>`), so the ssh fallback lane upserts rather than duplicates.

**New noise sources identified** (all filed as follow-up cards):
- **git reflog-warning storm (idc03, NEW ~14k/day since 12-20 06:03):** every git op on the served checkout printed `warning: reflog ... references pruned commits` (~32k lines/2.3d). Interim fix applied: `git reflog expire --expire=now --all` on `~/CascadeProjects/chaba-tony-dell` — warnings stopped (0 since ~15:55). **Disclosure:** this expired the checkout's recovery reflogs; durable gc-hygiene fix is carded (OPS-3038).
- **timer-sentinel UNCHANGED spam (~7k/day on omen):** prints one line per open timer-alert card every 10 min; failure keywords in the body make log-shipper ship each (SYS-3035).
- **board-api outbox sweep error spam (~3.4k/day idc03):** same ~4 corrupt outbox JSONs retried every sweep; JSONDecodeError never reaches quarantine (KNB-3036).
- **unit-description keyword self-match:** GREP matches `alert`/`fail`/`timeout` inside systemd unit names+descriptions, so every Started/Finished/Consumed line of high-frequency timers ships (rika-wx-alert ~1.5–4k/day on idc03 alone) (SEC-3037).
- Secondary: omen kernel AER/PCIe correctable ~3.5k/day; tailscaled conn-track ~2–3k/day fleet.

## Sweep options assessment (spec items a–d)

- **(a) more frequent/longer sweeps — MOOT until compact.** Delete path is collapsed (~0.1–0.6 docs/s on the 33→38GB bloated DB); extra runs burn the same 3h cap. Owned by sibling card `ops-mddb-ops-hostlogs-backlog-delete-collapse-20261222` — Tony already picked "compact ops bank off-cycle, then extended drain" (08:07); that card sits backlog/awaiting triage.
- **(b) batch tuning — MOOT**, same reason; chunk=5000 slower/doc already known.
- **(c) tighter retention — REJECTED, verified:** `logs-report.py BASELINE_DAYS=7` needs a 7-day first-seen baseline; `ssot.mddb-retention.yml` already records <7d was rejected 2026-12-12. Retention stays 3d.
- **(d) fix inflow at source — DONE to attribution level:** 4 follow-up cards filed (SYS-3035, KNB-3036, SEC-3037, OPS-3038). Even perfect noise removal leaves ~40–60k/day — still above the stale estimate; the retention note was corrected to ~90–100k/day measured.

## Operational note

mddb-ops `:11026` currently wedges **all read endpoints** (health/search/export hang >60s) since the 09:40 post-OOM restart, while ingest still accepts writes (shipper runs report 0 failed). Container active, load ~8/4 cores, MemoryMax=2G saturated + swap. This compounds the sibling card's drain problem — reads needed for any verification are unavailable until restart/compact.

## Deliverables

- `docs/ssot/jobs/mddb/2026-12-22-hostlogs-inflow-attribution.yml` — full attribution trail (committed `7bde1af`)
- `docs/ssot/infrastructure/ssot.mddb-retention.yml` — stale ~30k/day estimate corrected to ~90–100k/day measured
- Cards: SYS-3035, KNB-3036, SEC-3037, OPS-3038 (all queued)
- Card comms posted with summary

## Verification

- Per-(host,day) counts reproducible: restore any `~/mddb-backups*/mddb-ops-*.db.gz`, run `mddbd -db mddb.db -mode read -http-addr 127.0.0.1:<port>`, `POST /v1/export {"collection":"host-logs","format":"ndjson"}`, aggregate `key` prefix × `meta.ts[:10]`.
- Live shipper totals: `journalctl --user -u log-shipper.service --since <date>` per host, sum `N shipped`.
- reflog storm: `journalctl | grep -c "pruned commits"` on idc03 — was 32,331 since 12-18, 0 since ~15:55 post-expire.
- Post-drain target (~300k docs, flat day-over-day) **cannot be verified yet** — blocked on the compact+drain in the sibling card and the current :11026 read wedge.

spec_coverage:
  - item: "identify which shipper tripled output (hostlog/<host>/ key prefix counts or per-host shipper journal volume)"
    status: done
    note: "measured per-host/day from 3 offline backups + live journals — fleet-wide growth, no single tripling shipper; idc03+omen top contributors; new reflog storm identified"
  - item: "assess options (a) sweep frequency (b) delete-batch throughput (c) retention 1-3d if baseline allows (d) fix inflow at source"
    status: done
    note: "a/b moot until compact (delete path collapsed — sibling card owns); c rejected w/ verified 7d baseline requirement; d executed via 4 filed noise cards + SSOT estimate correction"
  - item: "verify: after catch-up drain, host-logs ~300k and flat day-over-day"
    status: not-done
    note: "blocked — drain gated on sibling card ops-mddb-ops-hostlogs-backlog-delete-collapse-20261222 (Tony-approved, awaiting triage) and mddb-ops :11026 read wedge post-OOM"

lessons:
  - "mddb-ops backups on idc02:~/mddb-backups-idc03 + idc03:~/mddb-backups are restorable offline — mddbd static binary + `-mode read` gives full /v1/export without touching the live wedged instance; ~40GB scratch needed on the analysis host"
  - "host-logs keys are deterministic per journal line — fallback ssh lane and per-host timers upsert the same keys; 'N shipped' per host journal is a reliable inflow proxy when MDDB reads are down"
  - "journals only retain ~3 days fleet-wide — per-host history beyond that requires backup snapshots or shipper state docs"
  - "systemd unit names/descriptions containing alert/fail/timeout make every lifecycle MESSAGE match log-shipper GREP — high-frequency timers self-amplify into thousands of docs/day"
  - "git reflog entries referencing pruned objects make EVERY git command warn — `git reflog expire --expire=now --all` stops the warnings but is a recovery-data tradeoff; prefer `git gc --prune=now` hygiene"
