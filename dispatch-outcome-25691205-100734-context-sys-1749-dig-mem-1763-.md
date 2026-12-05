# Dispatch outcome — litellm-working-set-dig (MEM-1783 / SYS-1749+MEM-1763 context)

## What was done
Read-only memory dig on idc03's litellm.service (user unit -> podman
`ghcr.io/berriai/litellm:main-stable`, litellm 1.105.0 / Python 3.13.16,
uptime ~20.5h since the 2026-12-04 13:39 cap deploy). No restarts, no
config changes. Gathered: systemctl show, /proc status+smaps(+rollup),
cgroup memory.current/peak/swap/events/stat, two 10-min deltas,
journald OOM/restart history, host-wide VmSwap ranking, sar swap/RAM
data, litellm config.yaml (68 routes, fallbacks, callbacks), drop-in
cap files, and repo SSOT job/card history.

## Verdict
**Dormant accumulation via allocator retention — leak-shaped ratchet,
not a live-object leak, not legit working set.** The ~3.8G swap is cold
glibc-malloc heap: the [heap] VMA is 4.2GB virtual with ~4.0G touched
(559M RSS + 3.46G swap, 86% parked). CPython never calls malloc_trim,
so freed chunks stay in the arena and the kernel swaps the cold tail.
Proof of dormancy: cgroup workingset_refault_anon +2 pages over 10min
while pgscan_direct sustains ~3.3k pages/sec; memory.current +3MB and
VmRSS/VmSwap identical across the delta — flat at memory.high. RSS
~1.1-1.3G is the real working set for this config (~2x the generic
300-600MB floor; consistent with the steady state that forced two cap
raises). Uncapped it ratchets to host OOM — pre-cap history shows 5
global OOM kills on Dec-04. Under caps it is contained but in permanent
direct-reclaim thrash (memory.high events ~18k/min). litellm is the
host's largest swap holder (3.76G of ~10G used). idc02 has no litellm.
Host oversubscription is systemic (Committed_AS 37G/16G, swap 91%) —
already carded in idc03-structural-capacity.

## Recommendations posted (no fix implemented, per card)
- (a) No cap change — High/Max already calibrated; SwapMax excess can't
  drain without fault-back/restart.
- (b) RECOMMENDED: weekly restart timer — filed follow-up card
  `litellm-weekly-restart-cadence-to-reset-97c28b` (MEM-1785).
- (c) Optional: upgrade litellm 1.105.0; investigate 70
  RouterRateLimitError bug-report bursts/24h.
- (d) Host genuinely undersized — capacity decision already carded,
  awaiting Tony.

## Deliverables
- Findings comment posted on card `litellm-working-set-dig`.
- Job record: `docs/ssot/jobs/infrastructure/2026-12-05-litellm-working-set-dig.yml`.
- Follow-up card MEM-1785 created via board-api for the restart cadence.

## How to verify
- Card comms on `litellm-working-set-dig` (findings comment).
- Job record YAML in this worktree.
- On idc03: `systemctl --user show litellm.service -p MemoryCurrent,MemorySwapCurrent`;
  `grep -E 'VmRSS|VmSwap' /proc/$(pgrep -f 'litellm --config' | head -1)/status`;
  `cat /sys/fs/cgroup/user.slice/user-1000.slice/user@1000.service/app.slice/litellm.service/memory.stat | grep -E 'refault|pgscan'`.

lessons:
- "/proc/PID/smaps has NO blank lines between VMAs — parse on header lines, not blank separators (first parser silently produced zero rows)."
- "workingset_refault_anon ~0 + pgscan_direct in the thousands/sec is the cleanest dormancy proof for swapped anon."
- "memory.swap.current can sit ABOVE memory.swap.max indefinitely — over-cap lazy drain only reclaims on fault-back or restart; a swap ceiling alone cannot shrink dormant swap."
- "Global OOM kills pick by oom_score_adj, not footprint — litellm's anon-rss at kill time was only 62-244M because most of its footprint was already swapped; check VmSwap/swapents when triaging OOM victims."
- "podman exec into the litellm container hangs under host memory pressure — use /proc/<pid>/smaps and cgroup files instead (same-uid readable)."
