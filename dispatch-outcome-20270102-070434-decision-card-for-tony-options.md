# Dispatch outcome — tony-dell-chronic-memory-pressure-desktop-bloat

Date: 2027-01-02 · Runner: idc02 · Branch: `dispatch/20270102-070434-decision-card-for-tony-options`

## What was done

Spec asked for a **decision card for Tony** on tony-dell's chronic memory pressure with
four options (a–d) and an explicit no-auto-kill constraint. Delivered:

1. **Live evidence sweep** (read-only SSH probes; nothing killed or changed on any host):
   - tony-dell @ ~07:05 ICT: load 2.4 (post-build calm; was ~20 during the gradle build),
     MemAvailable ~2.9G/15.3G, swap ~13.9G/16G (~87%, mostly stale — PSI mem avg60=0.05),
     up 7d11h / 20 sessions.
   - Accumulators confirmed: 2 stale `agy --hub` (67.6h/39.3h, ~340MB), devin-desktop
     renderer 825MB/33.7h, antigravity-ide 39h ×16 procs, chrome ×55, ollama BGE-M3
     embedding actively inferencing, rclone ×4, podman stack, postgres ×8.
   - Swap stack already sane: zram0 8G zstd prio100 + nvme0n1p2 8G prio-1,
     swappiness=10, zswap=Y, earlyoom armed with devin-desktop/devin avoid-list.
   - Netdata stock alarms (`/usr/lib/netdata/conf.d/health.d/`): `used_swap` warn>80
     fires continuously at ~87%; `/etc/netdata/health.d/` empty → option (d) is a
     trivial host-local override.
   - Build-host check: omen has full chaba-phone toolchain (JDK17, Android SDK, gradle
     daemon 8.9, last APK 2026-01-01 14:57) — builds already run there; idc02 is
     CPU-saturated (4c, PSI cpu avg60=9.5) → rejected as build target.
2. **Analysis report**: `docs/reports/2026-01-02-tony-dell-memory-pressure-options.md`
   — per-option evidence, cost/risk, verdicts, recommendation (a+b bundle).
3. **Board request raised** on the card: `tony-dell-memory-pressure-is-workload-bo-7cf1cf`
   with six clickable options — (a) builds→omen, (b) hygiene policy, (c) zram/swap tuning,
   (d) netdata dell-only sensitivity, (a+b) bundle, no-action — **suggested: a+b**.
   Request text surfaces Tony's prior 12-31 "close — no further action" answer on the
   parent card (OPS-3369) so the re-ask is explicit.

## Result

Awaiting Tony's pick. No host state was modified — this card's spec was the decision
itself. Follow-up implementation (whatever option wins) belongs in new card(s).

## How to verify

- Request on card: `GET /cards` → comms/requests for
  `tony-dell-chronic-memory-pressure-desktop-bloat` (request id above).
- Report: `docs/reports/2026-01-02-tony-dell-memory-pressure-options.md`.
- Spot-check live numbers: `ssh tony-dell 'free -h; cat /proc/pressure/memory; swapon --show'`.

spec_coverage:
  - item: "Decision card for Tony — options (a) builds off dell, (b) desktop hygiene policy, (c) zram/zswap tuning, (d) netdata sensitivity dell-only"
    status: done
    note: "Board request tony-dell-memory-pressure-is-workload-bo-7cf1cf raised with all four options (+a+b bundle +no-action), suggested=a+b; evidence report docs/reports/2026-01-02-tony-dell-memory-pressure-options.md"
  - item: "Do NOT auto-kill user processes — needs Tony's call on what stays resident"
    status: done
    note: "Zero mutations on tony-dell; all probes read-only (ps/free/proc/ss/ssot). Option (b) explicitly deferred resident-process decisions to Tony."

lessons:
  - "idc02 is NOT a build host despite ssot.host-capacity 'capacity-absorber/idlest' label — 4 cores, carries fleet dispatch, CPU PSI was avg60=9.5 during this session. omen (12c/31G) is the real headroom + already the de-facto chaba-phone build host (JDK17+SDK+gradle caches, publish-apk.sh is host-independent → idc03 channel)."
  - "tony-dell accretion signature: check 'ps -eo etimes,rss,comm' — stale agy --hub (gemini CLI hubs, ports 43633/46655) and devin-desktop renderers live for days; swap% stays ~87% as STALE pages (swappiness=10) with PSI~0 — high swap alone ≠ active thrashing."
  - "dispatch-guard blocks shell commands that merely READ docs/ssot/kanban/cards/*.yml (even python yaml.safe_load) — use the read tool for card YAML inspection."
  - "tony-dell netdata is stock /usr/sbin/netdata; host-local alarm overrides go in /etc/netdata/health.d/*.conf (dir currently empty); stock sources at /usr/lib/netdata/conf.d/health.d/ (used_swap warn>80 is the alarm that fires at ~87% swap)."
  - "board-api POST /request accepts dict options {id,label}; 'suggested' must equal one option id — a 5th 'bundle' option is a clean way to recommend composing non-exclusive levers."
