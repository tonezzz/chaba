# Dispatch outcome — phone-node-chaba (OPS-2605), attempt 2

## What happened

Prior attempt failed at executor level (opencode lane exit=1 after ~16s CPU —
infra failure, not a work failure). This run (devin, tony-dell) found the phone
in a live blackout and root-caused it.

## Root cause found (new)

Honor PowerGenius `CachedFreezerManager` freezes the entire `com.termux` UID
cgroup (`/sys/fs/cgroup/uid_10218/pid_5347/cgroup.freeze=1`) whenever the
screen is off behind the keyguard. TCP ports keep accepting (kernel) while
userspace is frozen → ssh banner timeouts, :8000 blackhole — the recurring
"doze blackout" seen all week. Verified-ineffective mitigations:
`cached_apps_freezer=disabled`, `device_config activity_manager/use_freezer=false`,
deviceidle whitelist, appops RUN_ANY_IN_BACKGROUND, TermuxService FGS,
`dumpsys deviceidle disable`. The app only unfreezes while the display is
awake (~1–3 min windows), which is enough for adb-driven recovery and ssh.

## Changes (commit 0f244e1d616 on dispatch branch)

- `docs/ssot/apps/ssot.apps.android-node.yml` — the catalog file that was
  written to the idc03 served checkout 2026-12-18 but never committed
  (still `??` untracked there). Landed with corrections: tailscale rename
  honor-x5d → **chaba-phone verified** via `tailscale status`, svc.sh
  supervision map (5 supervisors), actual phoneapp route inventory,
  SIM/LTE status, TP-Link PSK still unknown.
- `docs/kb/android-honor-freezer-recovery.md` — full runbook: symptom,
  root cause, ineffective mitigations, adb recovery sequence, durable fix.

## Live remediation performed on the phone

- adb wake sequence (`KEYCODE_WAKEUP` + `wm dismiss-keyguard` +
  `am start com.termux/.app.TermuxActivity`) → Termux unfroze.
- Found and killed a stale manually-spawned `phoneapp.py` + its parent debug
  `bash -c` that held :8000 while svc.sh's instance crash-looped on
  EADDRINUSE (#49 respawns). svc.sh respawned a clean phoneapp.
- Verified healthy in-window: 5 svc.sh supervisors + sshd + dcim-sync-loop
  alive; `/kanban` 200 in ~4ms, `/status.json` 200 in ~6ms.
- Set `screen_off_timeout=600000` during diagnosis (left in place; marginal
  effect while locked).
- ssh access note: tony-dell's key is NOT authorized on the phone — only
  idc03's `~/.ssh/id_ed25519_phone` is. Access path: adb from any host →
  wake → `ssh` on idc03 → inner ssh to phone.

## Correction to earlier card comms

The 2026-12-19 19:09 comms claimed phoneapp gained `/api/services` +
`/api/svc_restart` + status chips. The deployed `~/phoneapp.py` (382 lines,
md5 dfa890e9…) has neither — in-app service restart was never actually
deployed. svc.sh supervision IS real and working.

## Board state

- Progress + findings posted to card comms.
- Request raised: Honor Settings → Battery → App launch → com.termux →
  Manage manually (auto-launch + secondary launch + run-in-background ON).
  Suggested option marked. This is the only durable fix found; powergenie's
  per-app DB has no adb-writable key. Physical unlock also restores service
  until next lock+sleep.

spec_coverage:
  - item: "rename tailscale device"
    status: done
    note: "verified via tailscale status — device is now chaba-phone (was honor-x5d); SSOT updated"
  - item: "ssot.apps.android-node.yml catalog"
    status: done
    note: "committed 0f244e1d616 on dispatch branch (file existed only as untracked on idc03); content corrected for 12-19 state"
  - item: "Google-OAuth login for Immich"
    status: done
    note: "verified working 2026-12-18 per card comms (Tony logged in, GCP consent published) — no work needed this run"
  - item: "TP-Link PSK for phone"
    status: not-done
    note: "Tony-only: PSK unknown, wifi_networks_saved documents TP-Link_C4DC/_5G not saved"
  - item: "node stays reachable as Chaba node (implicit ongoing goal)"
    status: partial
    note: "services verified healthy in awake windows; recurring CachedFreezerManager blackouts need Tony's App-launch manual setting (request raised) or physical unlocks"

lessons:
  - Honor MagicOS freezes the whole Termux UID cgroup on lock+sleep regardless of FGS/whitelists/cached_apps_freezer — only an awake display or powergenie per-app 'App launch: manage manually' prevents it; adb can't write that DB.
  - adb wake sequence that unfreezes Termux: KEYCODE_WAKEUP + wm dismiss-keyguard + am start com.termux/.app.TermuxActivity; verify via /sys/fs/cgroup/uid_10218/pid_5347/cgroup.freeze -> 0; window lasts ~1-3min.
  - Phone ssh only accepts idc03's id_ed25519_phone — tony-dell has no authorized key; access is adb (any host) -> wake -> ssh-on-idc03 -> ssh-to-phone.
  - svc.sh respawn loops + a stale manual process = EADDRINUSE crash-loop; check for orphan python procs holding :8000 before assuming service death.
  - Card comms can overstate deploys — verify routes on the actual deployed file (phoneapp.py lacked /api/services claimed 19:09).
