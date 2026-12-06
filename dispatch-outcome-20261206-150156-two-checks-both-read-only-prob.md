# Dispatch outcome — embed-upstream-health-watch (2026-12-06)

Card: embed-upstream-health-watch (MEM-1887), branch
`dispatch/20261206-150156-two-checks-both-read-only-prob`, commit
`ed2eb0eaf28` (20 files, +1293/-9). Not pushed (dispatch rule).

## What was built

Two read-only threshold probes, both alerting via deduped board-api
`/inbox` focus-inbox entries (never Telegram, OPS-0581 exit-0 contract —
same channel as retry-storm-watch / netdata-nodes-watch):

1. **`scripts/ops/embed-upstream-watch.py`** — job `embed-upstream-watch`
   on idc03, `every: 15min`. GETs embed-pool-shim `/health`
   (`EMBED_SHIM_HEALTH_URL`, default `http://100.102.134.91:11436/health`
   — tailnet listen; the shim does NOT bind loopback). Per PRIMARY
   upstream flags: wins==0 over a rolling sample window (8 ticks ≈ 2h,
   traffic-floored at `EMBED_WATCH_MIN_WINS=30`, counter-reset guarded),
   `last_ms > 3x` primary median (`EMBED_WATCH_SLOW_MULTIPLIER`), and
   `dead==true` while host:port still accepts TCP (dead+unreachable =
   host-down class, not flagged). Deferred overflow legs excluded by
   design. State `~/.local/state/embed-upstream-watch.json`, dedup 12h.

2. **`scripts/ops/nvidia-driver-drift.py`** — job `nvidia-driver-drift`
   on tony_omen, `every: 30min`. Compares `/proc/driver/nvidia/version`
   kernel module vs modal dpkg userspace version across
   `nvidia-*`/`libnvidia-*` driver packages; flags version-skew
   (userspace ahead = OPS-1882 "reboot pending" class), userspace split
   (partial upgrade), module-not-loaded, and `/var/run/reboot-required`
   pending with nvidia/kernel packages. `nvidia-smi` probe is
   detail-only — its NVML error is quoted into alerts. Fleet-safe (no
   nvidia → silent exit 0). State `~/.local/state/nvidia-driver-drift.json`,
   dedup 24h.

All thresholds are env vars (`EMBED_WATCH_*`, `NVD_*`) per the MEM-1881
tunability requirement.

## Declared + rendered

- `docs/ssot/infrastructure/ssot.jobs.yml`: +2 job entries.
- `systemd/generated/`: new unit pairs for both jobs, PLUS re-rendered
  accumulated drift (idc02 `mddb-ops-growth-check`, idc03
  `mddb-backup-offload`/`socket-census-audit`/`hotmail-mail-archive`,
  tony_dell `gold-thb-usd-lab` content sync) — `render-jobs.py --check`
  OK (356 jobs, 8 hosts) and `GeneratedTree` test green.
- **Install is NOT done** (dispatch doesn't deploy): post-merge run
  `render-jobs.py --host idc03 --ids embed-upstream-watch --install` and
  `--host tony_omen --ids nvidia-driver-drift --install`.

## Adjacent live bug found + fixed

`scripts/ada/embed-probe.py` defaulted `EMBED_SHIM_HEALTH_URL` /
`EMBED_SHIM_ADDR` to `127.0.0.1:11436`, but the shim binds only
`100.102.134.91:11436` (verified: loopback refused, tailnet 200). Since
today's embed-probe-reindex-self-dos deploy, the probe's shim leg read
"health unavailable" every tick → `shim_degraded=true` stuck in
`~/.local/share/ada/embed-queue.state` → `_kick_reindex` permanently
suppressed. Defaults now point at the tailnet listen; verified live:
`check_embed_shim()` → `upstreams=2/2alive defer=1/2 embed_probe=ok
2088ms`, degraded=False. Takes effect on idc03 at next repo sync after
merge — until then the live probe stays degraded-suppressed.

## Verified

- Live `--no-alert` runs: embed-upstream-watch against the real shim
  (2 primaries, 0 findings — correctly quiet); nvidia-driver-drift on
  con01 (no nvidia → silent exit 0).
- OPS-1882 shape reproduced in tests: module 595.99.02 vs userspace
  595.112.07 → version-skew + reboot-pending findings.
- `pytest tests/ops/` — 280 passed incl. 20 new tests (2 pre-existing
  env-dep collection errors: numpy/PIL missing on con01, unrelated).

## Caveats / follow-ups

- The `last_ms > 3x median` leg is mathematically dormant with exactly
  2 primaries (slower last_ms can never exceed 3x the pair mean; also
  `timeout_s=16` caps last_ms). It gains teeth when MEM-1881 adds
  primary legs — documented in the trail doc.
- idc02 primary currently degraded-but-winning (consec=3,
  last_ms ~12.8s) — wins==0 will catch a full flatline.
- kk-mac still in live shim defer_upstreams (enabled:false in SSOT,
  converge pending) — out of scope (deferred legs unchecked).
- Trail doc: `docs/ssot/jobs/monitoring/2026-12-06-embed-upstream-health-watch.yml`.

lessons:
- embed-pool-shim /health stats are cumulative since process start —
  wins==0-over-window checks need cross-tick state + a traffic floor +
  counter-reset guard; "wins" counts only the race winner.
- The shim binds ONLY its tailnet IP (100.102.134.91:11436), not
  loopback — embed-probe.py's 127.0.0.1 defaults were silently wrong
  and left shim_degraded stuck true, suppressing reindex kicks.
- With exactly 2 racing primaries, "last_ms > 3x fleet median" can
  never fire (mean-of-pair bound + 16s timeout cap) — the leg needs
  >=3 primaries to have teeth.
- render-jobs.py full-host render also repairs pre-existing
  declare/render drift; GeneratedTree test enforces tree==manifest.
