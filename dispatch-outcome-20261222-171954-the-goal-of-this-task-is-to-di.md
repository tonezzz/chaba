# dispatch outcome — chaba-phone-termux-boot-did-not-restore-9494a6 (OPS-2995)

## Result: ROOT CAUSE DIAGNOSED + VERIFIED on-device — not a Termux:Boot defect

Termux:Boot "failed" because **Android 15 FBE/direct-boot withholds
BOOT_COMPLETED until first user unlock**, and the phone rebooted ~06:50
+07 while still locked. It sat dark ~5h; tailscaled (system always-on
VPN) still came up, producing the misleading signature "tailnet alive,
all TCP dead". The boot chain itself is intact and **proven working**:
the deliberate 11:52:01 reboot + 11:54:36 unlock delivered
BOOT_COMPLETED and every service (sshd:8022, phoneapp:8000,
telemetry, board-watch, dcim-sync, nest-agent) auto-started by
11:55:15 — verified via `/proc/<pid>/stat` starttimes, no manual
Termux open needed.

Contributing trigger: battery hit **2% at 03:58 +07** (last
`telemetry.jsonl` entry before an ~8h gap); the phone died/throttled
~04:00–04:15 (watchdog adb flaps, last contact 04:15:32) and rebooted
~06:50 on charger.

## What changed

- `docs/ssot/jobs/infrastructure/2026-12-22-chaba-phone-termux-boot-fbe-unlock-gate.yml` — full verified timeline, root cause, positive control, residual risk (new trail doc).
- `docs/ssot/apps/ssot.apps.android-node.yml` — added the FBE/BOOT_COMPLETED-unlock-gate finding to `known_issues`.
- Card comms posted with the diagnosis; `spec_verified: 2026-12-22` stamped via /card-set.
- Follow-up card **OPS-3050** `phone-watchdog-prolonged-outage-alert` filed: watchdog logged ssh=fail ~7h with no alert path — add prolonged-outage alert (tailnet-up + ssh-dead >30min) + post-boot :8000 consumer check.

## How to verify

- On phone (via idc03): `ssh -i ~/.ssh/id_ed25519_phone -p 8022 tony@100.92.65.6 'uptime -s; ps -ef | grep svc.sh'` — boot 11:52:01, supervisors since 11:55:14.
- `~/telemetry.jsonl` gap: last pre-outage `2026-12-21T20:58:02Z` (batt 2%), first post `2026-12-22T04:55:30Z`.
- `~/.termux/boot/00-start.sh` → `~/start-all.sh`; `cmd package list packages | grep termux` shows com.termux.boot installed.
- Prior-session logcat forensics in card comms (14:19): BOOT_COMPLETED sent 11:54:36 after unlock, BootReceiver spawned 11:55:23.

## spec_coverage

- item: "diagnose why Termux:Boot failed to restore services after the 2026-12-22 ~06:50 reboot"
  status: done
  note: "root cause = FBE withholds BOOT_COMPLETED until first unlock; phone rebooted locked ~06:50 and stayed locked ~5h. Verified via on-device process starttimes, telemetry.jsonl gap, boot chain contents, prior logcat forensics"
- item: "investigate Termux:Boot configuration (~/.termux/boot hook)"
  status: done
  note: "00-start.sh present/executable/correct, delegates to idempotent start-all.sh; com.termux.boot installed; chain proven by 11:55:14 auto-start after unlock"
- item: "investigate system logs on the affected device (BOOT_COMPLETED delivery, termux logs)"
  status: done
  note: "logcat forensics already on card (BOOT_COMPLETED withheld until unlock, delivered 11:54:36); corroborated with /proc starttimes + telemetry.jsonl + nest-agent.log"
- item: "without inventing unverified hostnames or paths"
  status: done
  note: "all paths/hosts verified live on-device or in repo (idc03 jump, ~/.ssh/id_ed25519_phone, /data/data/com.termux/files/home/...)"
- item: "root-cause diagnosis recorded in card notes OR verified configuration fix"
  status: done
  note: "diagnosis posted to card comms + trail doc; automated startup verified working post-unlock (no config fix needed — platform constraint)"
- item: "(brief) add post-boot verification step to phone-watchdog"
  status: not-done
  carded: OPS-3050
  note: "watchdog has no alert path at all — scoped as follow-up card rather than an unattended patch to the actively-versioned v3.9 daemon"

lessons:
  - "tailnet-alive + all-TCP-dead after a phone reboot = check lock state first: Android FBE withholds BOOT_COMPLETED until first unlock, so Termux:Boot legitimately never runs on a locked reboot — not a Termux defect"
  - "phone telemetry.jsonl gap-start reveals the real kill time: last entry 03:58 +07 at batt 2% — the 'reboot' was downstream of battery exhaustion, not a spontaneous boot failure"
  - "/proc/<pid>/stat field 22 (starttime jiffies) + btime/uptime -s gives exact process start wall-times — decisive for 'did autostart actually run' forensics when logs are ambiguous"
  - "pgrep-guarded idempotent start-all.sh tolerates concurrent invocations (4 raced at 11:55:14, svc.sh dedup kept one supervisor per service) — but it also means 'who launched it' can stay genuinely ambiguous; don't over-claim"
  - "phone-watchdog on idc03 has zero alerting — a 7h total outage produced only log lines; detection-gap follow-ups need their own card, not a footnote"
