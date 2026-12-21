# dispatch outcome — phone-watchdog-v39-widget-deploy spec-gap remainder (20261221-183810)

## Result: PARTIAL — keyguard verified; ~3.5min clean locked widget-thaw window, then phone-wide outage

The phone locked naturally at ~18:24 +07 (heartbeats `locked=yes`), giving a
real locked production window without forcing the keyguard. A 13-min
~15s-cadence sampler ran on idc03 (`/tmp/v39-locked-verify.csv`, copy in
`docs/ssot/jobs/infrastructure/2026-12-21-phone-watchdog-v39-locked-verify.csv`).

**Clean locked widget-thaw verified 18:42:39–18:46:00 (11/11 live samples):**

- `mDreamingLockscreen=true` in every sample — keyguard stayed engaged
  through all pokes; routine pokes never dismiss it.
- Widget thaw executing in production: stamp
  `/sdcard/Android/media/com.termux/watchdog-thaw.stamp` age 0–7s at every
  sample (~5s poke cadence) — on-phone shortcut task ran per poke.
- ssh `tony@100.92.65.6:8022` ok + phoneapp `:8000/status.json` 200 in
  11/11 samples.
- Invisibility: `mCurrentFocus=NotificationShade` in 11/11 — Termux never
  foregrounded (widget APP_SHELL path genuinely invisible).
- Freeze: `uid_10218/cgroup.freeze=0`, critical `pid_5347` (com.termux/sshd)
  =0, `pid_2445` (com.termux.widget)=0 throughout. `pid_11700`
  (com.termux.api, cached) showed transient freeze=1 at some instants —
  normal CachedFreezer engagement on a non-critical cached process.

**Incident at ~18:46:20:** transport died ahead of the thaw layer — adb
shell began timing out (poke gaps 17s→89s), `adb endpoint dead` flapping
every ~60s, ssh ok→fail 18:47:20, phoneapp 000, and `tailscale status`
reports **chaba-phone offline** (last seen ~18:49). Manual probes: adb
connect intermittently reached `device` state but `shell`/`exec-out` hung;
after disconnect, reconnect timed out. This is deeper than the classic
Termux cgroup blackhole (runbook: adbd shell keeps working there) —
consistent with full-device suspend/doze, WiFi loss, or power event.
**Not a widget-path failure**: the widget helper executed successfully on
every poke up to the last live sample. The watchdog stayed in guard with
pokes + ssh-fail bypass + Termux-foreground escalation armed. Still dark
at dispatch end (~35min, exceeding the ~30min historical dark period);
LAN path exhausted too (tony-dell nmap of 192.168.2.0/24 on
8000/8022/5555 found nothing; phone's last wifi was TONY-IP 172.20.10.3,
unreachable from chaba hosts). Recovery now needs a doze-maintenance/
alarm/motion wake or physical intervention — watcher
`/tmp/v39-recovery-watch.log` on idc03 kept logging `adb_shell=fail`
through 19:21 +07.

## spec_coverage

- item: "keyguard"
  status: done
  note: "mDreamingLockscreen=true in 11/11 locked samples; watchdog heartbeats locked=yes since 18:24; routine pokes never dismiss keyguard; detection path (keyguard_locked) exercised live"
- item: "10-minute locked verification (brief)"
  status: partial
  note: "~3.5min of clean locked widget-thaw evidence (all signals green) before phone-wide transport outage at 18:46; outage documented as separate event — see trail doc"

## Files

- Trail: `docs/ssot/jobs/infrastructure/2026-12-21-phone-watchdog-v39-locked-verify.yml`
- Evidence CSV: `docs/ssot/jobs/infrastructure/2026-12-21-phone-watchdog-v39-locked-verify.csv`
- Sampler + recovery watcher left on idc03: `/tmp/v39-locked-sampler.sh`, `/tmp/v39-recovery-watch.log`

lessons:
  - "tailscale status peer line contains BOTH 'active;' (relay session) and 'offline, last seen' — parse the 'offline' token, not 'active', when checking peer liveness"
  - "a specimen of the deep-outage failure mode: adbd get-state=device can succeed while adb shell/exec-out hang (rc=124) — transport-alive != shell-alive; check shell, not just get-state"
  - "when the phone goes fully dark (tailscale offline + adbd connect timeout), no remote path remains — only doze-maintenance/alarm/motion/physical wake recovers; document and wait, don't thrash reconnects"
  - "locked-state verification does not require forcing the keyguard — the phone locks naturally when the operator stops using it; watch heartbeats for locked=yes and sample then"
