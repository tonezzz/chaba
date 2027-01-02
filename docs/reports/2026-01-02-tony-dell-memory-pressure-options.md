# tony-dell chronic memory pressure — decision options for Tony

Card: `tony-dell-chronic-memory-pressure-desktop-bloat` · Date: 2027-01-02 · Author: devin (dispatch, idc02)
Parent investigation: `netdata-alert-flood-host-pressure` (OPS-3369) — see its 2026-12-31 comms for the full census.

**Context Tony should know:** on 2026-12-31 the parent card raised "tony-dell memory is
workload-bound, not a bug — how to proceed?" and Tony answered **"close — no further
action"**. This card re-asks the same underlying question as a structured decision with
four concrete options; "leave it alone / monitor only" remains a legitimate choice.

## Live snapshot (2026-01-02 ~07:05 ICT, post-build)

| metric | value | note |
|---|---|---|
| load | 2.40 / 3.51 / 3.80 | calm now; was ~20 during the gradle build |
| Mem | 14Gi total, ~2.9Gi MemAvailable | 11Gi used |
| Swap | ~13.9Gi / 16Gi used (~87%) | mostly **stale** pages, not thrashing |
| PSI memory | some avg60=0.05, avg300=0.15 | was avg60=4.5 / avg300=8.7 at investigation |
| uptime | 7d 11h, 20 login sessions | desktop is genuinely in use (xrdp/xfce) |

Swap layout: `/dev/zram0` 8G zstd @ prio 100 (nearly full, 7.8G used) + `/dev/nvme0n1p2`
8G @ prio -1. `vm.swappiness=10`, `zswap=Y`, `vm.page-cluster=3`, no `/swapfile`.
`earlyoom -r 3600 --avoid '(^|/)(devin-desktop|devin)$'` is armed since boot.

## What's actually resident (the accumulators)

- **agy --hub ×2** — stale Antigravity hubs: PID 1332806 (port 43633, **67.6h** old, 138MB)
  and PID 2428476 (port 46655, **39.3h** old, 200MB), both `--add-dir=~/AgyProjects`.
- **devin-desktop** — 33.7h old; single renderer PID 3668292 at **825MB RSS** + ~14 helper procs.
- **antigravity-ide** — 39h old, 16 procs (~1.5G per 12-31 census).
- **chrome ×55** — ~3.9G RSS / ~1.5G swap (12-31 census).
- **ollama + llama-server** — BGE-M3 embedding pinned resident (`pin-bge-m3` card);
  actively inferencing (54% CPU at probe time) — legitimate workload.
- rclone ×4, podman containers (~11 conmon/fuse-overlayfs/pasta), postgres ×8, tomcat java (7.5d).

Already-automated hygiene that exists today: `devin-desktop-triage` (4x/day — detects
devin-desktop failure signatures, reaps clean worktrees, never auto-kills user procs),
`devin-vacuum-idle` (4x/day sessions.db vacuum in idle windows), `earlyoom`, tmp-janitor.

## Option analysis

### (a) Schedule/limit heavy builds off dell → omen
- **Evidence for:** the gradle/kotlin daemon building chaba-phone was the demonstrated
  burst driver (load ~20, PSI avg300=8.7). tony-omen already IS the build host in
  practice: `~/chaba-phone` @ main `ba5a9ba`, JDK 17.0.21.1+2, Android SDK, gradle daemon
  8.9 caches populated, last APK built 2026-01-01 14:57. `publish-apk.sh` is host-independent
  (pushes to the idc03 tailnet channel; phone self-updates). omen: 12 cores, load ~6,
  15G MemAvailable.
- **idc02 is NOT a good build target** despite the card brief: only 4 cores and currently
  CPU-saturated (PSI cpu some avg60=9.5, avg300=19.2 — it carries fleet dispatch incl.
  this session). Use omen; idc02 only for tiny overflow.
- **Cost/risk:** low. Mostly a policy + a guard note; watch the dirty-tree divergence
  (dell and omen `~/CascadeProjects/chaba-phone` both have the same uncommitted file set —
  pick one canonical build checkout, pull before building).
- **Verdict:** highest-leverage structural fix — removes the proven burst driver.

### (b) Desktop hygiene policy — restart IDEs/renderers, close stale agy hubs
- **Evidence for:** the chronic state IS accumulation — two agy hubs (67h/39h), a 33h
  devin-desktop renderer at 825MB, 39h IDE, 55 chrome procs. Swap stays ~87% even when
  PSI is calm because stale pages never fault back (swappiness=10).
- **What Tony must decide:** what stays resident and the cadence — e.g. "agy hubs idle
  >24h get closed", "desktop apps restart weekly", "chrome keeps running". Per spec we do
  NOT auto-kill user processes; a notify-only hygiene timer is possible after the policy
  is set (targeting e.g. `agy --hub` with etimes>24h and no client connections).
- **Verdict:** attacks the chronic half of the problem; cheap but needs Tony's call on
  resident processes.

### (c) zram/zswap tuning or swap file review
- **Evidence:** config is already sane — zram 8G zstd at prio 100 absorbing first,
  nvme swap as overflow, low swappiness, zswap on. Current 87% swap with PSI ~0 means
  stale allocation, not thrashing; tuning won't reclaim it.
- Marginal upside only: zram disksize 8G→12G, or `vm.page-cluster=0`. A `swapoff/swapon`
  flush is NOT recommended now — only ~3G MemAvailable, it would thrash.
- **Verdict:** low value alone; revisit only if PSI thrashing returns.

### (d) Reduce Netdata sensitivity for dell only
- Stock alarms fire on dell continuously: `used_swap` warn>80/crit>90 → sysadmin
  (dell sits ~87%), `ram_in_use` warn>80. `/etc/netdata/health.d/` on dell is empty —
  a host-local `system.swap.conf` override (warn 95 / crit 98) silences the chronic
  noise while `oom_kill`, `ram_available`, `ram_in_use` stay armed. Inherently
  dell-scoped (config lives on dell).
- **Verdict:** 5-minute, zero-risk noise trim; treats the symptom not the pressure —
  natural companion to any other option.

## Recommendation

**(a) + (b) bundle** — (a) removes the proven burst driver with the toolchain already
on omen; (b) is the only option that shrinks the chronic resident set, and it inherently
needs Tony's resident-process call. (d) is a trivial add-on either way. (c) skip unless
thrashing returns. "No action" stays available given the 12-31 precedent.
