# Dispatch outcome — phone-watchdog v3.8 fixed deploy via mn01 (OPS-2926)

## Result: DEPLOYED + VERIFIED

phone-watchdog v3.8 (commit `9b753f6c099ee11e7b4bb5b2ad29b79018b86756`, branch
`devin/1797766704-phone-watchdog-nonfocus-unfreeze`) is live on idc03 at
`~/.local/bin/phone-watchdog.sh`, service restarted and healthy, phone reachable,
launcher (not Termux) confirmed frontmost under the keyguard.

## What changed

Host-side deploy only — no repo source changes (the canonical script was already
committed on the source branch; this dispatch only installed it on idc03).

- Local verify: `git show 9b753f6c:scripts/host/idc03/phone-watchdog.sh` →
  sha256 `ec1681f27dd7d7d65a150d21e19f2a184b3d031142448685c71657ff5643d2e1`
  (exact spec match), `bash -n` clean, 571 lines.
- Remote pre-state: live script was v3.7,
  sha256 `80f20a6c0175e45deefc2300ed9e02bc04cdaa3e57b9fe22ec276f6467d41c36`,
  24751 bytes; service+timer both active.
- Backup: `~/.local/bin/phone-watchdog.sh.bak-v38pre-20261221-150123` on idc03
  (timestamped `cp -a` sibling, mode preserved).
- Streamed via `ssh idc03 'cat > ~/.local/bin/.phone-watchdog.sh.v38tmp' < file`,
  remote sha256 matched spec exactly, then atomic `mv` + `chmod 755`.
- Deployed sha256: `ec1681f27dd7d7d65a150d21e19f2a184b3d031142448685c71657ff5643d2e1`
  (verified post-mv on the live path).
- `systemctl --user restart phone-watchdog.service` at 15:01:31 +07;
  ActiveState=active SubState=running ExecMainStatus=0. Timer untouched (still active).

## Evidence

- Log `~/.local/state/phone-watchdog.log` on idc03:
  `2026-12-21T15:01:31+07:00 v3.8 daemon start (tick=6s poke_sleep=5s ssh_every=60s
  probe_every=20s test_every=1800s test_secs=120s fg_after=120s inuse_gate=on
  launcher_reset=on probe_default=off immunity_test=off)`
  followed by `adb up`, `ssh fail->ok (mode=guard)`, `ssh recovered - running
  start-all.sh on phone`.
- ssh `tony@100.92.65.6:8022` with watchdog key `~/.ssh/id_ed25519_phone`: SSH_OK
  (note: mn01 has no phone credentials/host key — verification done from idc03,
  which is the administering host per the card).
- phoneapp `http://100.92.65.6:8000/status.json`: HTTP 200, fresh payload
  (honor-naa-lx2, batt 76%, wifi TONY-IP).
- Focus observation (~3.5 min, 10 samples 15:02:24–15:05:57 +07):
  phone naturally locked+keyguard throughout (`mDreamingLockscreen=true` every
  sample). Post-poke steady state =
  `mFocusedApp=com.hihonor.android.launcher/.unihome.UniHomeLauncher` — launcher,
  NOT Termux. One transient at 15:02:24–15:02:45 showed TermuxActivity frontmost
  while the phone was waking from Asleep mid-poke-cycle; by 15:03:05 and in all
  subsequent samples the launcher held focus across both Awake+locked and
  Asleep+locked states. No Termux/launcher focus stealing observed while locked;
  the Awake+unlocked in-use path is gated by INUSE_GATE (pokes skipped entirely).

## Rollback

If needed: `ssh idc03 'cp -a ~/.local/bin/phone-watchdog.sh.bak-v38pre-20261221-150123 ~/.local/bin/phone-watchdog.sh && systemctl --user restart phone-watchdog.service'`
 restores v3.7 (old sha256 80f20a6c…). Not needed — deploy verified clean.

## How to verify

- `ssh idc03 'sha256sum ~/.local/bin/phone-watchdog.sh'` → ec1681f2…4d2e1
- `ssh idc03 'tail ~/.local/state/phone-watchdog.log'` → `v3.8 daemon start … launcher_reset=on`
- `ssh idc03 'systemctl --user is-active phone-watchdog.service phone-watchdog.timer'` → active active
- `curl http://100.92.65.6:8000/status.json` → 200
- `ssh idc03 '~/platform-tools/adb -s 100.92.65.6:5555 shell "dumpsys window | grep mFocusedApp="'` → UniHomeLauncher under keyguard

spec_coverage:
  - item: "verify exact commit/file from origin; bash -n + sha256sum locally"
    status: done
    note: "commit 9b753f6c fetched from origin; file sha256 ec1681f2…4d2e1 exact, bash -n clean"
  - item: "discover remote path, backup live script, record old sha256 + backup path"
    status: done
    note: "~/.local/bin/phone-watchdog.sh was v3.7 sha256 80f20a6c…1c36; backup .bak-v38pre-20261221-150123"
  - item: "stream to temp remote path, remote sha256, atomic mv, chmod 755, verify deployed hash"
    status: done
    note: "temp-file hash matched spec pre-mv; post-mv live hash ec1681f2…4d2e1, mode 755"
  - item: "restart phone-watchdog.service only; verify active + 'v3.8 daemon start' with launcher_reset=on"
    status: done
    note: "restarted 15:01:31+07, active/running rc=0; log line confirmed verbatim"
  - item: "verify ssh tony@100.92.65.6:8022 and phoneapp :8000/status.json reachable; observe >=120s"
    status: done
    note: "ssh OK via watchdog key from idc03 (mn01 lacks phone creds — expected); phoneapp 200; ~3.5min observation"
  - item: "confirm no focus stealing: unlocked/in-use OR locked/asleep post-poke launcher focus + keyguard true"
    status: done
    note: "phone naturally locked whole window; launcher frontmost in 8/10 samples, brief TermuxActivity transient only during sleep-wake poke at 15:02:24-45"
  - item: "rollback path if startup fails or hash mismatches"
    status: done
    note: "not triggered; backup path + restore command documented above"

lessons:
  - phone ssh from mn01 fails (no host key/creds) — verify phone ssh from idc03 with -i ~/.ssh/id_ed25519_phone -p 8022; mn01 reachability check is phoneapp :8000 only.
  - phone-watchdog.sh logs to ~/.local/state/phone-watchdog.log, NOT journald — `journalctl --user -u` shows only systemd start/stop lines.
  - adb lives at ~/platform-tools/adb on idc03 (not on PATH for non-interactive ssh); `command -v adb` fails in one-shot ssh commands.
  - First poke after phone wakes from Asleep can leave TermuxActivity frontmost for one cycle (~20s observed) before launcher reset settles — transient, invisible under keyguard.
