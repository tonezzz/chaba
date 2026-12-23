# Dispatch outcome — phone-watchdog-v36-parser-hotfix-deploy

## What was done

Deployed PR #392 head `2160ab284e0`'s `scripts/host/idc03/phone-watchdog.sh`
to idc03 `~/.local/bin/phone-watchdog.sh` (host-only; no repo commit/push).

The delta vs the previously-live `4f6ecf95d01` copy is a single-line parser
fix in `exempt_now()`: `sed 's/^[^=]*=//'` → `sed 's/^.*mExemptPkgList *[:=] *//'`,
so the powergenius dump's colon format (`mExemptPkgList: [...]`) is parsed
correctly. Verified the live dump indeed uses `mExemptPkgList:` (colon).

## Deploy evidence (idc03, 2026-12-20 ~22:51 +07)

- Source: `git show 2160ab284e0:scripts/host/idc03/phone-watchdog.sh`,
  sha256 `64232309e055d08eb0d29a7235a943ae1a1de5c8cff0773833caf57e80343189`
- Pre-deploy live sha256 was `5f00c4e179a5...` = sha256 of `4f6ecf95d01`'s
  script (confirms the "left at 4f6ecf95d01" premise).
- Backup: `~/.local/bin/phone-watchdog.sh.bak-v36parser-20261220-225113`
  (rollback = restore it + `systemctl --user restart phone-watchdog.service`)
- Install: `install -m 0755` over `~/.local/bin/phone-watchdog.sh`
- Post-deploy live sha256: `64232309e055d08e...` — prefix `64232309e055d08e` ✓
- `bash -n ~/.local/bin/phone-watchdog.sh` → OK (also checked staged copy
  pre-install)
- `systemctl --user restart phone-watchdog.service` → `is-active` = active,
  SubState=running, new ExecMainPID 3685933
- Daemon log (`~/.local/state/phone-watchdog.log`, 22:51:13):
  `v3.6 daemon start (tick=6s poke_sleep=5s ssh_every=60s probe_every=20s
  test_every=1800s test_secs=120s fg_after=120s inuse_gate=on
  exempt_check=on)` ✓
- Mode remained `guard` through a pre-existing ssh outage
  (ok->fail 22:45:18, recovered 22:55:34) — no probe-mode flip, no
  user-visible change, as expected.

## mExemptPkgList re-check (run once, post-recovery)

`adb -s 100.92.65.6:5555 shell 'dumpsys powergenius -a'` →
`mExemptPkgList: [com.netease.cloudmusic, com.tencent.mobileqq, ...,
com.hihonor.HnMultiScreenShot]` — 40 elements, **com.termux ABSENT**
(exact-element check via the new parser pipeline → ABSENT).

Note: the phone was mid-outage during the first attempts (adb shell timing
out, ssh fail since 22:45:18 — pre-dating this deploy). The check succeeded
after the watchdog recovered ssh at 22:55:34. That outage is the phone's
normal degraded-window behavior, not caused by the deploy.

## spec_coverage

```yaml
spec_coverage:
  - item: "deploy exactly commit 2160ab284e0's scripts/host/idc03/phone-watchdog.sh to idc03 ~/.local/bin/phone-watchdog.sh"
    status: done
    note: "installed via install -m 0755; live sha256 64232309e055d08e..."
  - item: "fresh timestamped backup"
    status: done
    note: "~/.local/bin/phone-watchdog.sh.bak-v36parser-20261220-225113"
  - item: "restart phone-watchdog.service"
    status: done
    note: "systemctl --user restart; active/running, new PID 3685933"
  - item: "verify live sha256 prefix 64232309e055d08e"
    status: done
    note: "64232309e055d08eb0d29a7235a943ae1a1de5c8cff0773833caf57e80343189"
  - item: "verify bash -n"
    status: done
    note: "clean on staged copy and on live file post-install"
  - item: "verify service active"
    status: done
    note: "systemctl --user is-active = active"
  - item: "verify log line `v3.6 daemon start` with exempt_check=on"
    status: done
    note: "phone-watchdog.log 22:51:13 daemon-start line carries exempt_check=on"
  - item: "expected: no probe-mode flip / no user-visible change"
    status: done
    note: "mode=guard throughout incl. a real ssh outage+recovery cycle"
  - item: "re-check exact mExemptPkgList element once, report present/absent"
    status: done
    note: "ABSENT — 40-element list has no com.termux entry"
  - item: "rollback path: restore fresh backup and restart"
    status: done
    note: "documented above; backup file in place on idc03"
  - item: "post comm line beginning `no-op: host-only idc03 parser-hotfix deployment completed;`"
    status: done
    note: "posted to card comms with evidence"
```

## lessons

- `dumpsys powergenius -a` on this device emits `mExemptPkgList:` with a
  COLON — the pre-hotfix `s/^[^=]*=//` parser could never match it; the
  2160ab284e0 fix is required for exempt detection to work at all.
- idc03 phone-watchdog is a systemd **user** unit
  (`systemctl --user`), not a system unit — `systemctl status` (system)
  reports "could not be found".
- The phone regularly enters multi-minute ssh/adb-degraded windows; the
  exempt re-check needed ~4min of retry patience after deploy. Deploy
  verification itself (sha/bash -n/service/log line) does not depend on
  phone responsiveness.
- `adb connect`/`get-state` can report `device` while `adb shell` still
  times out during freeze windows — shell probe, not get-state, is the
  real readiness signal.
