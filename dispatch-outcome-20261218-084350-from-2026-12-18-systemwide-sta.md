# Dispatch outcome — fleet-status-host-vitals-heartbeat (attempt 2)

## What changed

Commit `56f145f47a7` on `dispatch/20261218-084350-from-2026-12-18-systemwide-sta`
(2 files + new trail doc, 3 files total):

- `scripts/chaba/fleet-status.py` (+481 lines):
  - **A. HOST-VITALS** — `collect_vitals()` probes all 9 spec'd hosts
    (tony-dell, tony-omen, con01, idc02, idc03, michael-ha, mn01,
    kk-mac, tony-macbook) in parallel via `ssh_route.py`, one fail-soft
    ssh each (15s timeout). Sectioned remote command parses on both
    Linux (`free -m`, `systemctl --failed`) and macOS (`vm_stat`,
    `sysctl`). Renders a worst-first markdown table (up/load/mem%/disk%/
    fail/lvl). Thresholds per spec: disk >85% warn / >95% crit, mem
    avail <10% warn (<5% crit). Snapshots append to
    `~/.local/state/fleet-vitals.jsonl` (30d retention); `disk_forecast()`
    does least-squares over 14d and renders `disk%(~Nd)` days-until-full.
  - **B. HEARTBEAT** — `update_heartbeat()` merges each render host's
    pulse into `~/.local/state/fleet-heartbeat.json` on BOTH tony_dell
    and mn01 (never idc03 — atomic `.new`+`mv` write). Render flags any
    expected pulser (the 3 chaba-fleet-status job hosts) stale >30h.
    Never-written entries are skipped so pre-deploy hosts don't
    false-alert; zero readable stores reports "stores unreachable".
  - **C. COMMON-CAUSE** — crit/down vitals build a `causes` map; the
    jobs section marks affected hosts `idc03:27*`, prints a
    "suspected host cause" line, and appends `— suspected: host disk
    97%` to worst-job and dark-jhs lines.
- `docs/ssot/infrastructure/ssot.jobs.yml` — chaba-fleet-status note
  updated (was "never live probes" — now documents both probes).
- `docs/ssot/jobs/monitoring/2026-12-18-fleet-status-host-vitals-heartbeat.yml`
  — decision/runbook trail.

## Verification

- `fleet-status.py --check` on con01: 9 hosts probed, table rendered,
  heartbeat line rendered; RC=0.
- Real run seeded `fleet-heartbeat.json` on tony-dell AND mn01 (verified
  via ssh) + first `fleet-vitals.jsonl` snapshot.
- Synthetic render test: idc03 disk 97% crit → `idc03:1*`, suspected-
  cause line, per-job annotation, forecast cell — all present.
- `parse_vitals` unit-checked vs synthetic linux + macOS outputs.
- `ssot.jobs.yml` re-validated with `yaml.safe_load` (an apostrophe in
  the single-quoted note broke it once — fixed).

## Notes / caveats

- Existing `chaba-fleet-status` units (tony_dell/tony_omen/idc03,
  daily 07:35) pick up the new code on next repo sync — no
  render-jobs --install needed (exec path unchanged).
- Forecast needs ~3 daily snapshots before first `~Nd` appears.
- michael-ha (publickey denied from con01), kk-mac and tony-macbook
  (ssh timeout — asleep) render as `down`; honest signal, and none are
  JHS hosts so no false job annotations. If noisy, scope VITALS_HOSTS
  per render host later.
- Attempt 1 died in ~4s with no diff — likely an environment/startup
  failure, not a code problem; this attempt implemented cleanly.

lessons:
- ssot.jobs.yml notes are single-quoted YAML scalars — an apostrophe silently breaks the whole file; grep notes for ' before committing
- read_source() conflates 'ssh unreachable' with 'state file absent' — heartbeat reads needed an explicit `if [ -f ]; then cat; else echo '{}'` remote cmd
- dead-man pulse must skip never-written entries or every host false-alerts 'never' between deploy and first run
