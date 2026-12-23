# dispatch outcome — phone-watchdog-v39-widget-deploy (20261221-171530)

## Result: DEPLOYED (with one required on-phone fix, upstream follow-up filed)

phone-watchdog **v3.9 widget-thaw is live on idc03** running PR #392 head
`744c513350cd` (contains required `ae00daeef2d` + token-hardening commit).
Deployed `~/.local/bin/phone-watchdog.sh` sha256
`5fd9f460a38dd1bf1c358b94a02ccb1c504aa16d80d82a7d702c64c0f12ded0f`
(byte-identical to git blob `23ffe27a`). Service restarted; log shows
`v3.9 daemon start ... routine_thaw=widget-helper`.

## What was done

1. **Widget helper provisioned on chaba-phone** via
   `phone-watchdog-widget-token-bootstrap.sh --test` run on idc03 — RC=0.
   Secret `/data/local/tmp/.config/secrets/phone-watchdog-widget.env` and
   helper `/data/local/tmp/chaba-termux-widget-thaw` both chmod 600; token
   never printed, never leaves the phone, no host-side backup written.
2. **Stamp-path fix (deviation from PR head, required):** PR-head bootstrap
   stamps executions to `/sdcard/Android/data/com.termux/files/` — UNWRITABLE
   on this Honor build even for the app uid itself (verified: ls/mkdir
   Permission denied via Termux ssh). Widget task executed (logcat: launch ->
   "Executing task" toast) but stamp never landed -> helper would always
   time out -> silent FileReceiver fallback every poke. Repointed stamp to
   `/sdcard/Android/media/com.termux/watchdog-thaw.stamp` (verified
   Termux-writable + shell-readable); re-ran `--test` -> RC=0, real widget
   execution stamp-observed. `phone-watchdog.sh` itself is unchanged PR head.
   Follow-up card **OPS-2936** filed to patch PR #392 before merge.
3. **Installed** `phone-watchdog.sh` with timestamped backup
   `~/.local/bin/phone-watchdog.sh.bak-v39pre-20261221-173728` (v3.8,
   sha256 ec1681f2...), atomic mv, chmod 755, hash re-verified.
4. **Restarted** `systemctl --user restart phone-watchdog.service` (user
   unit; timer backstop untouched). Journal clean; service active.

## Verification evidence

- hash: deployed sha256 == PR-head blob; service active; log line
  `routine_thaw=widget-helper` present.
- no token leakage: zero UUID-pattern lines in `phone-watchdog.log`.
- ssh `tony@100.92.65.6:8022` ok + phoneapp `http://100.92.65.6:8000/status.json`
  200 on every sample (also reachable from mn01 directly).
- rollback readiness: `.bak-v39pre-20261221-173728` + older
  `.bak-v38pre-20261221-150123` present; `PHONE_WATCHDOG_WIDGET=off` env
  override restores exact v3.8 routine path (line 263 of deployed script).
- ~28 min of ~15s sampling (`/tmp/v39-monitor{,2}.csv` on idc03, ~100
  samples): phone stayed Awake+unlocked the whole window (operator active,
  focus moved freeaRDP -> ai.cognition.devin) — in-use gate correctly
  suppressed all pokes: focus stayed on the user's app, zero Termux/widget
  focus events, stamp_age grew monotonically (no executions), uid_10218 +
  pid_5347 `cgroup.freeze` stayed 0 in every sample, ssh/phoneapp ok+200 in
  100/100 clean samples, watchdog heartbeats all `mode=guard locked=no
  ssh=ok`.

## Caveat — locked production window

The phone never naturally locked during the observation window (operator
actively using it; per precedent the keyguard is never forced). The locked
widget-thaw path is therefore verified by: (a) `bootstrap --test` RC=0 on the
exact deployed helper+task+token minutes before install, (b) OPS-2919's
34-poke locked-window verification of the same intent shape, (c) identical
per-poke code path armed behind the in-use gate. First natural lock will
exercise it in production; fallback to v3.8 FileReceiver+reset is automatic
on any helper failure.

Trail: `docs/ssot/jobs/infrastructure/2026-12-21-phone-watchdog-v39-widget-deploy.yml`.
Staging copies (fixed bootstrap sha256 38fc3151..., watchdog.sh) remain at
idc03:`~/phone-watchdog-v39-staging/`.

spec_coverage:
  - item: "provision chmod-600 widget helper without printing token"
    status: done
    note: "bootstrap --test RC=0 on idc03; secret+helper adb-pushed mode 600; token never printed/logged (0 UUID lines in watchdog log)"
  - item: "install phone-watchdog.sh with timestamped backup"
    status: done
    note: "bak-v39pre-20261221-173728; deployed sha256 5fd9f460 == PR-head blob 23ffe27a"
  - item: "restart service"
    status: done
    note: "systemctl --user restart phone-watchdog.service; active since 17:37:44 +07"
  - item: "verify hash/service/log"
    status: done
    note: "sha256 match, unit active, 'v3.9 daemon start routine_thaw=widget-helper' in phone-watchdog.log"
  - item: "ssh+phoneapp reachability"
    status: done
    note: "ssh :8022 ok + phoneapp :8000 200 on every ~15s sample for full window, from idc03 and mn01"
  - item: "keyguard"
    status: partial
    note: "mDreamingLockscreen sampled every ~15s (false throughout — phone stayed unlocked/in-use); no forced lock per precedent"
  - item: "invisibility/focus"
    status: done
    note: "in-use gate suppressed all pokes while Awake+unlocked; focus stayed on user's freeaRDP app, zero Termux/widget focus events in window"
  - item: "rollback readiness"
    status: done
    note: "timestamped backup + PHONE_WATCHDOG_WIDGET=off env path + older .bak-v38pre retained; phone-side artifacts harmless if left"
  - item: "10-minute locked verification (brief)"
    status: partial
    note: "10+ min observed but phone never locked (operator active); locked widget path proven via bootstrap --test + OPS-2919; engages on next natural lock"
  - item: "deploy exact PR head ae00daeef2d or later"
    status: done
    note: "744c5133 deployed for watchdog.sh byte-exact; bootstrap provisioning script carried a required 3-line stamp-path fix (OPS-2936) — watchdog runtime file is pure PR head"

lessons:
  - "phone-watchdog-widget-token-bootstrap.sh stamp path /sdcard/Android/data/com.termux/files is unwritable on Honor MagicOS even for the app uid — use /sdcard/Android/media/com.termux (app-writable, shell-readable); PR #392 needs the patch (OPS-2936)"
  - "widget 'Executing task' toast in logcat + activity finish-imm WITHOUT TermuxService start = validation passed but downstream silent failure — always verify the stamp/execution artifact, not just am start rc"
  - "systemctl phone-watchdog is a USER unit on idc03 (~/.config/systemd/user) — plain `systemctl status` reports 'could not be found'; use `systemctl --user`"
  - "scp/sftp to idc03 home is unreliable — stream files with `ssh idc03 'cat > path' < local` per OPS-2926 precedent"
  - "pkill -f <pattern> over ssh self-kills the remote shell when the pattern appears in its own cmdline — use pgrep -af '[x]' bracket trick or exact pids"
