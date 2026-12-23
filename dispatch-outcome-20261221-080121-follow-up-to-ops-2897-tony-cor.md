# Dispatch outcome — phone-watchdog-immunity-path-inspect (OPS-2898)

Follow-up to OPS-2897. Read-only verification of the phone-watchdog v3.6
immunity path on idc03. No host mutation, no repo commit/push.

## Result: watchdog is mode=guard; immunity path DID reach probe mode overnight

All evidence from idc03 `~/.local/state/phone-watchdog.log` (v3.6 daemon
start 2026-12-20T22:51:13+07, `exempt_check=on`) and live adb samples via
idc03 `~/platform-tools/adb -s 100.92.65.6:5555` (~08:05 +07).

### Log timeline since the 22:51 restart (all non-heartbeat lines)

- 22:51:13 v3.6 daemon start (exempt_check=on)
- 22:52–22:55 adb endpoint flapping; ssh fail 129s -> Termux FG escalation;
  ssh fail->ok 22:55:34, start-all.sh run
- 22:56:45 immunity test -> 22:58:49 **test inconclusive (asleep=0 locked=0)**
  — phone was awake during the 120s window; retest in 10m
- 23:09:09 immunity test -> 23:11:14 **IMMUNE: ssh survived Asleep+locked —
  probe-only mode, pokes stopped** (first probe entry)
- 02:16:33 ssh ok->fail (mode=probe) -> guard pokes resume; recovered
  02:17:29 (~56s transient flap), start-all.sh run
- 02:46:44 immunity test -> 02:48:50 **IMMUNE** -> probe again
- 03:20:41 ssh ok->fail (mode=probe) -> guard; recovered 03:21:37 (~56s)
- 03:51:44 immunity test -> 03:53:50 **IMMUNE** -> probe again
- 04:37:41 adb endpoint dead + ssh ok->fail (mode=probe) -> guard pokes
  resume; ssh fail 138s -> FG escalation. Phone fully unreachable
  (ep=none) until 07:44:15 — ~3h07m outage; heartbeats every ~25min all
  ssh=fail ep=none
- 07:44:15 adb up (wake sequence), 07:44:21 ssh fail->ok (mode=guard),
  start-all.sh run; locked=no from 07:48 (phone in use)

### Answers to the spec questions

1. Current/latest mode: **guard** (heartbeat 07:58:47 tick=3850,
   mode=guard locked=no ssh=ok ep=100.92.65.6:5555). Latest mode=probe
   window ended 04:37:41.
2. Not currently probe — but probe WAS entered 3x via the independent
   immunity path (23:11, 02:48, 03:53), each after ssh survived a real
   Asleep+locked window with pokes paused. Each entry self-corrected to
   guard on the next ssh failure — exactly the designed fail-safe.
3. Overnight immunity tests: 4 ran. 1 inconclusive because the phone did
   NOT reach Asleep+locked (asleep=0 locked=0). 3 IMMUNE. **Zero tests
   aborted by ssh drop** (no "immunity test aborted" line exists since
   restart; the two probe->guard flips at 02:16/03:20 happened BETWEEN
   tests, not during one).
4. Live phone state (~08:05, all read-only dumpsys/cat):
   - mWakefulness=Awake, mDreamingLockscreen=false (dumpsys window —
     note: mDreamingLockscreen lives in `dumpsys window`, NOT `dumpsys
     power`; the watchdog already reads it correctly there)
   - uid_10218 (= com.termux + .boot + .api) /sys/fs/cgroup/uid_10218/
     cgroup.freeze = 0 (not frozen; phone awake anyway)
   - deviceidle doze whitelist: `user,com.termux` and
     `user,com.termux.boot` PRESENT (uid 10218) — this is where Tony's
     toggles landed
   - powergenius mExemptPkgList: com.termux STILL ABSENT — exempt_now
     pipeline re-run live returned rc=1; zero `exempt:` lines in log
   - powergenius mNeverOptimizeApps / mStandbyUnprotectedApps /
     mSmartOptimizeApps also contain termux packages (different lists,
     do not exempt from CachedFreezer)
   - battery: level 28%, status=3 discharging, no charge source
   - TermuxService pid 5347 alive, holding termux:service-wakelock
     (~10.7h cumulative), fgRunning ~28h

### Interpretation

The exemption gap is real (mExemptPkgList unchanged — sibling card
`honor-app-launch-exemption-not-reaching-2322db` already tracks it), but
it no longer blocks reachability: the doze/user-whitelist entries from
Tony's toggles appear sufficient for sshd to survive Asleep+locked, so
the v3.6 immunity path reached probe mode on its own — the "no-code
alternative" documented in the v3.6 runbook worked. Probe mode is not
sticky-safe though: any transient ssh flap (~1min twice overnight, plus
the 3h outage) drops back to guard and pokes resume — which is the
designed behavior, and pokes are gated by the v3.5 in-use gate while the
phone is awake/unlocked.

Forward note: NEXT_TEST was deferred +1800s on every loop through the
04:37–07:44 outage, so the next immunity test is expected ~08:14+07;
with the phone currently Awake+in-use it will likely log another
`test inconclusive` unless a sleep window lands inside it.

The ~3h ep=none outage (04:37→07:44) is unexplained by the watchdog log
alone — adb endpoint died simultaneously with ssh, suggesting the phone
left the tailnet/network entirely (reboot, wifi loss, or deeper sleep
state). Battery now 28% discharging. Worth a glance if it recurs.

## spec_coverage

    spec_coverage:
      - item: "1. Inspect phone-watchdog.log since v3.6 restart (2026-12-20 22:51+07); report current/latest mode plus every immunity test / IMMUNE / test inconclusive / probe-mode / exempt: / ssh transition line"
        status: done
        note: "Full non-heartbeat log since restart extracted; timeline + all transition lines in card comm and this doc"
      - item: "2. Determine whether watchdog is currently mode=probe or guard; if probe verify ssh+phoneapp reachability and flip time"
        status: done
        note: "Currently guard (hb 07:58:47). Probe entries at 23:11/02:48/03:53 documented with flip-back times; ssh=ok verified via watchdog probes + live adb"
      - item: "3. If guard, determine whether immunity tests ran overnight and whether inconclusive (no Asleep+locked) vs aborted (ssh drop)"
        status: done
        note: "4 tests: 1 inconclusive (asleep=0 locked=0), 3 IMMUNE, 0 aborted"
      - item: "4. Sample current phone state read-only via adb: mWakefulness, mDreamingLockscreen, uid_10218 cgroup.freeze, battery/doze whitelist; no wake/lock/start/stop"
        status: done
        note: "All sampled ~08:05 via dumpsys/cat only; values listed above"
      - item: "5. Post comm beginning exactly 'no-op: watchdog immunity-path inspection completed;' with concise evidence"
        status: done
        note: "Posted to card at ~08:0x +07 via board-api /comment"

## lessons

- `mDreamingLockscreen` is dumped by `dumpsys window`, not `dumpsys power` — grep the right service or the locked check silently returns empty.
- Honor's "App launch" toggles land in deviceidle doze whitelists + powergenius mNeverOptimize/mStandbyUnprotected/mSmartOptimize — but NOT mExemptPkgList; CachedFreezer exemption needs a different Honor mechanism (tracked on honor-app-launch-exemption-not-reaching-2322db).
- The doze whitelist alone was enough for sshd to survive Asleep+locked — the v3.6 immunity path reached probe mode 3x overnight without mExemptPkgList ever changing; probe is not sticky (any ssh flap -> guard), which is correct but means probe coverage is intermittent until the real exemption lands.
- During multi-hour ssh=fail outages the watchdog defers NEXT_TEST by +1800s every loop, so the first post-outage immunity test lands ~30min after recovery, not immediately.
- adb endpoint death + ep=none for ~3h overnight (04:37-07:44) with simultaneous ssh loss = phone off tailnet entirely; check tailnet/netwatch if it recurs.
