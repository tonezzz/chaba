# Dispatch outcome — phone-node-chaba (OPS-2605), attempt 20261220-103930

Prior "failure" in the primer was the 2026-12-19 17:38 opencode-lane
exit=1 — an executor failure long superseded by later dispatches; nothing
to re-fix. This run covered the live remainder: "node stays reachable as
Chaba node".

## What was found

- Phone was **dark ~35 min** on arrival: tailnet `offline, last seen
  ~10:20`, all TCP dead from idc02 AND idc03, watchdog `ep=none` since
  10:39:58. Last ssh ok->fail was 10:24:39 — immediately after the 10:20
  immunity test paused pokes for 120 s.
- Two watchdog gaps let the freeze deepen while the guard appeared to
  run:
  1. `poke_daemon` only fired while the main loop's live `EP` was set —
     every `adb endpoint dead` -> `EP=""` removed POKE_FLAG, so pokes
     stopped for whole discover gaps (~15–65 s), exactly when the phone
     slides into Asleep and re-freezes.
  2. The 30-min immunity test paused pokes unconditionally — it fired at
     10:51:57 DURING the active outage, a guaranteed 120 s freeze on top
     of one.
- Cannot rule out that Tony's App-launch change (answered 08:37)
  force-stopped com.termux — sshd dead is indistinguishable from frozen
  while adbd is unreachable. Phone uptime was 21:21 at recovery (no
  reboot).

## What changed

- `scripts/host/idc03/phone-watchdog.sh` -> **v3.2**:
  - poke_daemon self-connects: `adb connect` on the cached EPFILE
    endpoint before each poke; POKE_FLAG gate uses `[ -s "$EPFILE" ]`
    instead of `[ -n "$EP" ]` — pokes keep firing through main-loop dead
    windows.
  - immunity test only starts when `LAST_SSH=ok`; while ssh=fail,
    NEXT_TEST defers by TEST_EVERY instead of pausing pokes.
  - poke command unchanged (v3.1-verified thaw path); accepted trade-off
    documented in header (stale-LOCKED `am start` edge during EP="" gaps).
- Deployed live: scp to idc03 `~/.local/bin/`, `systemctl --user restart
  phone-watchdog.service` — `v3.2 daemon start` 10:53:45 +07, active.
- `docs/kb/android-honor-freezer-recovery.md` — new v3.2 postmortem
  section (incl. force-stop-vs-frozen caveat: if dark for hours, phone
  may need one manual Termux open — watchdog cannot restart Termux
  services over adb).
- `docs/ssot/apps/ssot.apps.android-node.yml` — watchdog bullet v3.1->v3.2.
- `docs/ssot/jobs/infrastructure/2026-12-20-phone-watchdog-v32-outage-gaps.yml`
  — job trail.

## Verified live (idc03 + tailnet, 2026-12-20 ~10:56–11:01 +07)

- Phone recovered under v3.2: adb up 10:56:29 -> ssh fail->ok 10:56:30
  -> start-all.sh ran; one flap 10:58->10:59 recovered in ~55 s; ssh ok
  11:00:36.
- Consumer surfaces: `http://100.92.65.6:8000/status.json` = 200,
  `/kanban` = 200 (from idc02 tailnet).
- Immunity test behaved correctly: fired only while ssh=ok (10:59:10),
  ssh dropped 25 s into the poke pause -> aborted -> guard resumed ->
  recovered ~60 s. Confirms CachedFreezer still freezes without pokes —
  Tony's App-launch fix is either not applied yet or doesn't cover this
  subsystem.

## Spec coverage

spec_coverage:
  - item: "rename tailscale device"
    status: done
    note: "verified prior dispatch — device now chaba-phone (100.92.65.6)"
  - item: "ssot.apps.android-node.yml catalog"
    status: done
    note: "landed on master via eebe796f; this dispatch updates watchdog bullet to v3.2"
  - item: "Google-OAuth login for Immich"
    status: done
    note: "verified 2026-12-18 (Tony logged in, GCP consent app published)"
  - item: "TP-Link PSK for phone"
    status: done
    note: "closed by OPS-2782/spec-gap dispatch — both TP-Link_C4DC SSIDs saved via adb cmd wifi"
  - item: "node stays reachable as Chaba node (implicit ongoing goal)"
    status: partial
    note: "v3.2 deployed+verified live — bridged a 35-min outage to full recovery (ssh+:8000 all 200); CachedFreezer still freezes without pokes, so reachability remains mitigation-dependent until Tony's App-launch fix is confirmed or the immunity test passes"

## How to verify

- `ssh idc03 'tail ~/.local/state/phone-watchdog.log'` — `v3.2 daemon
  start`, sustained `ssh=ok`, no ok->fail flapping while pokes run.
- `curl http://100.92.65.6:8000/status.json` and `/kanban` — both 200.
- `systemctl --user is-active phone-watchdog.service` on idc03 — active.
- Deployed script md5 == repo `scripts/host/idc03/phone-watchdog.sh`.

lessons:
  - Watchdog poke loops must own their adb transport: gating pokes on
    the main loop's live endpoint creates dead windows exactly when
    recovery matters — self-`adb connect` in the poke daemon fixed it.
  - Never run a "pause pokes to test immunity" check while ssh=fail —
    it converts a managed outage into a guaranteed freeze.
  - sshd-dead vs cgroup-frozen is indistinguishable over adb while the
    phone is dark; if an outage exceeds ~1h suspect force-stop (App
    launch change) or physical state, not the freezer.
