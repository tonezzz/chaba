# Dispatch outcome — log-shipper-unit-description-keyword-selfmatch spec-gap remainder

## Scope

Parent card `log-shipper-unit-description-keyword-selfmatch` had one
uncovered spec item after attempts 1+2 merged: **"verified by shipper
journal delta + spot-check export"** (attempt-2 declared it partial —
mddb-ops `/v1/export` was wedged). This run delivered that verification.

## What was verified

**Shipper journal delta (real before/after, not simulated).** Deploy
boundary pinned by installed-file mtimes: 2026-12-22 17:11:23-31 +07 on
idc03/mn01/tony-dell/idc02 (38142 B, attempt-1 md5 `cec290a9`); tony-omen
selfmatch ~17:11 + the UNCHANGED surgical patch at 17:44 (38969 B,
verified via `.bak-20261222-1745-pre-unchanged` md5 = `cec290a9`).
Clean consecutive ~1 h runs with 0 failed posts:

| host | old-code run | new-code run | matched/h |
|------|--------------|--------------|-----------|
| idc03 | 16:37 → 1830 | 17:36 → 1079 | **-41%** |
| idc02 | 16:29 → 1767 | 17:28 → 1229 | **-30%** |
| tony-omen | 16:18 → 2005 | 17:16 → 1052 | **-48%** |

tony-dell/mn01 inconclusive (mddb outage distorted windows; mn01 volume
too small). con01 was still on the 34345 B pre-fix copy — patched in
this run to the merged file (md5 `4fabd5b3`, backup
`log-shipper.py.bak-20261222-pre-selfmatch`, 5/5 classify smoke tests
OK). idc01 remains offline 62 d.

**Spot-check export.** Consumer-side `/v1/export` of host-logs was
impossible — see below — so I ran the *producer-side* equivalent: the
installed idc03 copy's own `_journal()` + `_doc()` (the exact
GREP → GREP_DROP → classify → _cap_repeats → ingest-payload path,
cursors untouched/read-only) over the held post-17:53 backlog. Result:
**1623 docs** exactly as they would post to host-logs:

- **0** `Starting`/`Finished`/`Consumed` lifecycle docs — the
  bookkeeping verbs are gone.
- 72 `Started` + 40 `Stopped` docs remain — the verbs the fix
  deliberately keeps as `restart`-kind signal; all long-running units,
  none keyword-named (keyword units here are timer-triggered oneshots
  that emit Starting/Finished → dropped).
- **109 failure-shaped docs ship**, including genuine failures:
  `Failed to start embed-lane-news.service`, `kanban-commit.service`,
  `chaba-kanban-brief.service` (`code=killed`, `result 'timeout'`),
  `mddb-ops.service` failures.
- Live-journal `classify()` scan of the same window: 176
  lifecycle-shaped keyword-unit lines → `None`.

Export artifact: `/tmp/hl-spotcheck/shipper-dryrun.ndjson` on con01
(589 KB, 1623 docs) — regenerated anytime via the same one-liner
against `~/.local/share/log-shipper/log-shipper.py` on any shipper host.

## Infra incident found (already carded, evidence posted)

mddb-ops `:11026` wedged ~17:32 (accept backlog ~1250, every endpoint
dead — same class as the 2026-12-14 cms wedge). I ran the declared
`scripts/mddb/ops-daily-restart.sh` on idc03 at 19:34 (backup guard
passed) → health 200 in 2.5 ms; it **re-wedged ~19:53** (Recv-Q → 152,
`/health` timing out). `/v1/search|export|get` all unusable in wedge
windows; a ~7 min healthy window post-restart (host-logs-state search
5.6 ms) was too short for a 917k-doc export. Shippers fleet-wide have
been failing runs since ~15:40 (cursors hold, replay on recovery —
which itself feeds the congestion). Root cause already carded:
`ops-mddb-ops-hostlogs-backlog-delete-collapse-20261222` (626k expired
docs / 33 GB bloat) + `restart-cadence-evidence-2026-12` (mddb-ops sits
above MemoryHigh → throttle → health death). **No wedge watchdog
covers :11026** — `mddb-cms-wedge-watchdog` is :11027-only. Evidence
comment posted on the backlog card; a sibling dispatch is actively
working it (posted 19:51 evidence of the same 19:42 restart +
re-blackhole — that restart, not mine, was the 19:42 bounce; mine was
19:34).

## Residual finding → filed

App-level keyword self-match survives (different mechanism — keyword in
MESSAGE *body*, not unit name/description, so no trailer to strip):
emit_run JSON receipts (`{"job":"rika-wx-alert"}` → error kind,
~1.4k/day idc03) and board-janitor open-card id listings (~5k/day
idc03). Filed `log-shipper-app-output-keyword-selfmatch` (SEC-3062)
with measured rates and fix direction (drop success-shape receipts,
keep failure receipts).

## Files changed

- `docs/ssot/jobs/infrastructure/2026-12-22-log-shipper-lifecycle-selfmatch.yml`
  — added `verification_2` block (delta table, export results, mddb
  outage note, residual finding), updated `not_deployed`/`followups`.
- Host change (not in repo): con01 `~/.local/share/log-shipper/
  log-shipper.py` → merged classifier (backup kept).

## How to verify

- Journal delta: `journalctl --user -u log-shipper.service --since
  "2026-12-22 16:00"` on idc03/idc02/tony-omen — compare `lines
  matched` across the 17:11 install boundary.
- Export: on any shipper host, import
  `~/.local/share/log-shipper/log-shipper.py`, call `_journal(host,
  user, None, "")` + `_doc(r)` per row (read-only on cursors), grep
  the ndjson for `Starting|Finished|Consumed` (expect ~0) vs
  `Failed to start|Failed with result|code=killed` (expect present).
- con01: `md5sum ~/.local/share/log-shipper/log-shipper.py` =
  `4fabd5b31552eb123d7f867f47f54257`.

spec_coverage:
  - item: "verified by shipper journal delta + spot-check export"
    status: done
    note: real journal delta idc03 -41% / idc02 -30% / omen -48% matched per hour across the 17:11 deploy; spot-check export = 1623 production-path _doc() payloads from idc03 installed copy — 0 Starting/Finished/Consumed, 109 failure docs ship; mddb-side /v1/export environmentally impossible (mddb-ops wedged all session, already carded) — documented in job doc verification_2

lessons:
  - mddb-ops :11026 has NO wedge watchdog (cms-wedge-watchdog covers :11027 only) — wedge signature is `ss -tln` Recv-Q climbing on the listen socket + /health timeouts; ops-daily-restart.sh is safe to run manually (backup guard + health gate).
  - /v1/search on mddb ignores `query` (filter/list only) and times out on ~900k-doc collections regardless of filterMeta; /v1/export materializes the whole collection server-side before first byte — both unusable during congestion.
  - Shipper journal "N lines matched" is the post-classify count — clean consecutive hourly runs give a real before/after delta with zero mddb dependency.
  - The installed shipper copy's own `_journal()`+`_doc()` is a read-only dry-run export of exactly what would post (cursors untouched) — best available spot-check when mddb reads are down.
  - Installed-file mtime+md5 pins the deploy boundary for before/after journal analysis; omen's `.bak-*-pre-unchanged` md5 proved which code each run used.
