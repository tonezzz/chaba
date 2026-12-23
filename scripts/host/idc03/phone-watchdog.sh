#!/usr/bin/env bash
# phone-watchdog v3 — daemon keepalive for the HONOR phone node (chaba-phone,
# tailnet 100.92.65.6). Deployed on idc03 at ~/.local/bin/phone-watchdog.sh;
# this repo copy is the canonical source (installed 2026-12-20, card
# phone-node-chaba-spec-gap-spec-gap).
#
# Why: Honor PowerGenius CachedFreezerManager freezes the whole com.termux
# UID cgroup whenever the device reaches mWakefulness=Asleep behind the
# secure keyguard. adb shell (uid 2000) is NOT in the frozen cgroup, so we
# can always poke the phone — but only if we poke often enough to keep it
# out of Asleep. The secure keyguard caps the effective screen timeout at
# ~10s (WindowManager userActivityTimeoutOverride=10000), so KEYCODE_WAKEUP
# must be re-sent every <10s.
#
# v2 (oneshot + 3min timer, poke-hold bursts) recovered each freeze in
# ~40-70s but left ~25-30% frozen gaps per cycle. v3 runs continuously:
#
#   guard  — KEYCODE_WAKEUP + TermuxActivity foreground every ~5s while the
#            keyguard is locked (or ssh is failing). Pauses pokes while
#            unlocked: an unlocked+asleep device does not freeze, and
#            poking then would hold the screen on. Pokes are harmless
#            while the phone is in use or charging
#            (stay_on_while_plugged_in).
#
# v3.1 (2026-12-20): KEYCODE_WAKEUP alone does NOT prevent CachedFreezer —
# observed ssh flapping all night with pokes on cadence. The freezer only
# skips non-cached apps, so each poke now also runs
# `am start -n com.termux/.app.TermuxActivity` (same adb shell call, ~free).
# Verified live: single `am start`/monkey unfroze pid_5347 cgroup.freeze
# 1->0 in ~3s and it stayed 0 for 5+min under poke-held Awake/locked.
#
# v3.2 (2026-12-20): two gaps found during a deep-outage postmortem.
# (a) poke_daemon only fired when the main loop's live EP was set — during
#     EP="" dead windows pokes stopped entirely and the phone re-froze
#     between discovers. The daemon now re-connects the transport itself
#     (`adb connect` on the cached EPFILE endpoint, ~free when already up)
#     and the flag gates on EPFILE existence, not live EP. Trade-off: with
#     pokes firing through EP="" windows the LOCKED flag can be stale, so
#     `am start` could briefly foreground Termux on an unlocked in-use
#     phone — accepted: that state needs EP="" AND ssh=fail simultaneously,
#     which means the node is already degraded. The poke command itself
#     stays unconditional (v3.1-verified thaw path).
# (b) the immunity test paused pokes even while ssh was already failing —
#     a guaranteed 120s freeze fired mid-outage (seen 10:51). Tests now
#     only start when LAST_SSH=ok and defer TEST_EVERY otherwise.
#
# v3.4 (2026-12-20): stop using TermuxActivity as the routine thaw path.
# v3.3's `am unfreeze --sticky` approach was disproven live on MagicOS:
# Honor PowerGenius still re-froze com.termux within seconds. The working
# non-focus lifecycle poke is an exported noHistory file-receiver activity:
# a SEND text intent carrying a loopback URL. With a no-op
# ~/bin/termux-url-opener it finishes immediately, thaws cgroup.freeze in
# ~1-6s, and does not move mFocusedApp away from the user's app. Guard mode
# uses that poke continuously, including while unlocked/in use. KEYCODE_WAKEUP
# remains a locked-screen/ssh-failure fallback; TermuxActivity foregrounding
# is only an escalation after ssh has stayed down for FG_AFTER seconds.
#
# v3.5 (2026-12-20): the v3.4 "nonfocus" receiver poke is NOT nonfocus.
# Live logcat forensics (card phone-watchdog-v34-termux-flash-regression):
# every TermuxFileReceiverActivity poke makes the com.termux process itself
# START TermuxActivity — the receiver's handleUrlAndFinish runs
# TermuxService ACTION_SERVICE_EXECUTE without EXTRA_BACKGROUND, and the
# service's default sessionAction opens the activity; Termux holds
# SYSTEM_ALERT_WINDOW so the background start succeeds. Result while the
# phone is unlocked+in use: TermuxActivity RESUMEs and takes window focus
# every ~5s (plus IME show + toast reposts) — Tony's "Termux issue is
# back". Exhausted invisible alternatives on this build: broadcasts to
# the (exported=false) TermuxOpenReceiver DO deliver from shell but cannot
# run inside a frozen process, so they cannot self-thaw; both content
# providers and RunCommandService are permission-walled before delivery;
# Termux:Widget is not installed and its execution token lives in
# unreadable shared_prefs. So v3.5 gates pokes on real device state: while
# the display is Awake AND the keyguard is dismissed (active unlocked
# use) CachedFreezer cannot engage, so pokes are skipped entirely — zero
# visible disruption. Locked/dozing/asleep states poke exactly as v3.4,
# invisibly behind the keyguard or off display. An ssh-fail flag bypasses
# the gate: a degraded node pokes regardless of use state. Residual: after
# pokes run while the phone sits asleep, TermuxActivity is left frontmost
# — on unlock the user may land on Termux once per sleep cycle (same as
# every prior thaw path; the residual is accepted because reachability is
# the watchdog's first priority).
#
# v3.6/v3.7 probe-mode lesson (2026-12-21): the original exemption theory was
# wrong. Honor's user-facing App-launch setting does reach powergenie as
# mNeverOptimizeApps, but not CachedFreezerManager.mExemptPkgList; the latter
# is a Honor-curated config whitelist for the disabled Google freezer. Even
# with com.termux correctly present in mNeverOptimizeApps, HnFreezerController
# can still freeze uid_10218. Overnight v3.6 evidence also showed 120s
# immunity-test false positives: probe mode flipped 3x, then self-corrected
# on ssh flaps and one ~3h outage. Probe mode removes the very pokes that
# keep adb/network/Termux recoverable, so v3.7 makes guard the normal
# permanent mode. The test/probe machinery remains only as an explicit
# experiment opt-in (PHONE_WATCHDOG_IMMUNITY_TEST=on), not production policy.
#
# v3.9 (2026-12-21): OPS-2919 verified the official signature-matched
# Termux:Widget NoDisplay shortcut path as an invisible thaw: 34 pokes over
# 180s, keyguard always engaged, node-critical cgroup never froze, ssh 33/33
# and phoneapp 32/32. Production now prefers that widget intent for routine
# pokes when its device-local helper is provisioned on the phone. The token
# stays only in a chmod-600 shell-local phone secret file, never in the
# helper, host backup, watchdog log, or adb command lines. If the helper is
# absent/fails or widget execution cannot be stamp-verified, the v3.8
# FileReceiver+launcher-reset path remains as the routine fallback;
# TermuxActivity remains only the sustained ssh-outage escalation.
#
# v3.10 (2026-12-22): OPS-3050 adds alerting and machine-readable status.
# When the tailnet path is up but ssh :8022 fails continuously for
# OUTAGE_ALERT_AFTER seconds, post one board-api alert per outage; ssh
# recovery clears the dedupe and triggers an asynchronous phoneapp :8000
# consumer-proof check. A small status JSON is also maintained for
# board-api /phone-status so Chaba App can render watchdog/outage state.
# Poke/thaw/focus policy is unchanged.
#
# v3.11 (2026-12-23): deadlock breaker for DEAD (not frozen) Termux.
# Post-reboot/FBE or force-stop leaves sshd absent; the FG escalation
# foregrounds TermuxActivity but nothing runs start-all.sh inside the new
# session, so ssh never recovers and maybe_startall can never fire.
# typeall_inject() types 'bash ~/start-all.sh' + ENTER into the Termux
# terminal via `adb shell input text/keyevent`, rate-limited by
# TYPEALL_EVERY (default 600s) and gated to ssh outages older than
# TYPEALL_AFTER (default 150s). Verified live 2026-12-23 ~09:52: manual
# injection revived sshd + all 5 svc.sh services in <60s. Caveat: during a
# sustained outage the text can interleave with a human typing in the
# Termux terminal — accepted, the command is idempotent.
#
# v3.12 (2026-12-23): OPS-3032 Chaba App heartbeat consumption, merged
# with the v3.11 typeall breaker above (both shipped as "v3.11" on
# parallel dispatch branches — this is the union, now v3.12).
# The app's HeartbeatAgent POSTs /phone-heartbeat every 5min; board-api
# lands it as ~/.local/state/phone-app-heartbeat.json. While that file's
# mtime is fresh (<APP_HB_MAX_AGE s, default 600) the app's own FGS is
# the keepalive, so GUARD pokes (NONFOCUS/POKE/FG escalation flags AND
# the typeall inject — it foregrounds TermuxActivity, i.e. a poke) are
# suppressed — no more adb wake/thaw cycles. Safety rails:
#   - every failed ssh probe refreshes APP_POKE_HOLD_UNTIL (+APP_POKE_HOLD,
#     default 1800s): suppression re-engages only 30min after the LAST
#     ssh failure, so a continuing outage can't inherit a stale hold.
#   - maybe_outage_alert is gated on suppression: ssh failing while the
#     app heartbeat is fresh is EXPECTED (Termux freezes on sleep once
#     pokes stop; the app owns the node via PhoneCmdAgent takeover), so
#     it must not post outage alerts.
#   - immunity-test/probe machinery and --once are unchanged; with no
#     heartbeat file (app absent/dead) behavior is identical to v3.11.
#
# Pokes run in a DEDICATED background loop (poke_daemon) gated by a flag
# file — idc03 runs at load ~20/4cores, and main-loop stalls (adb/ssh
# spawn latency, port scans) were stretching poke-to-poke past the 10s
# keyguard override and letting the phone sleep+freeze. The poke loop
# does one adb call + one file check per ~5s and nothing else, so it
# stays on cadence no matter what the main loop is doing.
#   test   — every TEST_EVERY s in guard, stop poking for TEST_SECS and
#            watch. If ssh survives an observed Asleep+locked window, the
#            freezer is no longer a threat -> probe mode.
#   probe  — EXPERIMENT ONLY when PHONE_WATCHDOG_IMMUNITY_TEST=on: no
#            pokes; ssh check every PROBE_EVERY s. Production default is
#            guard-only because 2026-12-21 live evidence showed short
#            immunity-test false positives and a long outage.
#
# ssh probes run ASYNC (background subshell -> result file) so a hung ssh
# can never stall the poke loop — poke cadence stays ~TICK s even during
# outages.
#
# adb endpoint discovery: cached last endpoint -> :5555 tcpip (tailnet+LAN)
# -> mDNS _adb-tls-connect -> throttled 30000-50000 scan of the tailnet IP.
# Wireless-debugging TLS survives reboot; adb tcpip :5555 does not.
#
# systemd: phone-watchdog.service Type=simple Restart=always; the existing
# phone-watchdog.timer (3min) stays as a backstop — `systemctl start` on an
# active service is a no-op.
#
# Env overrides: PHONE_WATCHDOG_TICK(6) SSH_EVERY(60) PROBE_EVERY(20)
#   TEST_EVERY(1800) TEST_SECS(120) SCAN_EVERY(600) FG_AFTER(120)
#   IMMUNITY_TEST(off) WIDGET(on — auto-fallback to FileReceiver when helper fails)
#   OUTAGE_ALERT_AFTER(1800) OUTAGE_ALERT_CARD(phone-node-chaba)
#   TS_CHECK_EVERY(60) APP_HB_MAX_AGE(600) APP_POKE_HOLD(1800)
# Manual single-shot recovery: phone-watchdog.sh --once
# Manual alert-path test: phone-watchdog.sh --test-alert
set -u

PHONE_TS=100.92.65.6
PHONE_LAN=192.168.2.78
ADB=$HOME/platform-tools/adb
KEY=$HOME/.ssh/id_ed25519_phone
STATE=$HOME/.local/state
EPFILE=$STATE/phone-watchdog.adb-endpoint
RESFILE=$STATE/.phone-watchdog-sshres
STATUS_FILE=$STATE/phone-watchdog-status.json
PHONEAPP_RESFILE=$STATE/.phone-watchdog-phoneapp-result
LOG=$STATE/phone-watchdog.log
mkdir -p "$STATE"
if [ -f "$LOG" ] && [ "$(stat -c%s "$LOG")" -gt 200000 ]; then
  tail -200 "$LOG" > "$LOG.tmp" && mv "$LOG.tmp" "$LOG"
fi

TICK=${PHONE_WATCHDOG_TICK:-6}
SSH_EVERY=${PHONE_WATCHDOG_SSH_EVERY:-60}
PROBE_EVERY=${PHONE_WATCHDOG_PROBE_EVERY:-20}
TEST_EVERY=${PHONE_WATCHDOG_TEST_EVERY:-1800}
TEST_SECS=${PHONE_WATCHDOG_TEST_SECS:-120}
SCAN_EVERY=${PHONE_WATCHDOG_SCAN_EVERY:-600}
FG_AFTER=${PHONE_WATCHDOG_FG_AFTER:-120}
TYPEALL_EVERY=${PHONE_WATCHDOG_TYPEALL_EVERY:-600}
TYPEALL_AFTER=${PHONE_WATCHDOG_TYPEALL_AFTER:-150}
[[ "$TICK" =~ ^[0-9]+$ ]] || TICK=6
[[ "$SSH_EVERY" =~ ^[0-9]+$ ]] || SSH_EVERY=60
[[ "$PROBE_EVERY" =~ ^[0-9]+$ ]] || PROBE_EVERY=20
[[ "$TEST_EVERY" =~ ^[0-9]+$ ]] || TEST_EVERY=1800
[[ "$TEST_SECS" =~ ^[0-9]+$ ]] || TEST_SECS=120
[[ "$SCAN_EVERY" =~ ^[0-9]+$ ]] || SCAN_EVERY=600
[[ "$FG_AFTER" =~ ^[0-9]+$ ]] || FG_AFTER=120
[[ "$TYPEALL_EVERY" =~ ^[0-9]+$ ]] || TYPEALL_EVERY=600
[[ "$TYPEALL_AFTER" =~ ^[0-9]+$ ]] || TYPEALL_AFTER=150
IMMUNITY_TEST=${PHONE_WATCHDOG_IMMUNITY_TEST:-off}
[ "$IMMUNITY_TEST" = on ] || IMMUNITY_TEST=off
OUTAGE_ALERT_AFTER=${PHONE_WATCHDOG_OUTAGE_ALERT_AFTER:-1800}
OUTAGE_ALERT_CARD=${PHONE_WATCHDOG_OUTAGE_ALERT_CARD:-phone-node-chaba}
TS_CHECK_EVERY=${PHONE_WATCHDOG_TS_CHECK_EVERY:-60}
BOARD_API=${PHONE_WATCHDOG_BOARD_API:-https://idc03.taila0626a.ts.net:10000}
[[ "$OUTAGE_ALERT_AFTER" =~ ^[0-9]+$ ]] || OUTAGE_ALERT_AFTER=1800
[[ "$TS_CHECK_EVERY" =~ ^[0-9]+$ ]] || TS_CHECK_EVERY=60
# v3.12: Chaba App heartbeat ingest (board-api /phone-heartbeat -> this
# file). Fresh mtime = app FGS alive = suppress adb GUARD pokes.
APP_HB_FILE=$STATE/phone-app-heartbeat.json
APP_HB_MAX_AGE=${PHONE_WATCHDOG_APP_HB_MAX_AGE:-600}
APP_POKE_HOLD=${PHONE_WATCHDOG_APP_POKE_HOLD:-1800}
[[ "$APP_HB_MAX_AGE" =~ ^[0-9]+$ ]] || APP_HB_MAX_AGE=600
[[ "$APP_POKE_HOLD" =~ ^[0-9]+$ ]] || APP_POKE_HOLD=1800
APP_POKE_HOLD_UNTIL=0   # v3.12: epoch until which ssh-fail history holds pokes on
OUTAGE_FLAG=$STATE/.phone-watchdog-outage-alerted
LAST_TS_CHECK=0
TS_UP=unknown
OUTAGE_ALERT_LAST_TRY=0
SSHOPT="-i $KEY -p 8022 -o BatchMode=yes -o ConnectTimeout=4 -o StrictHostKeyChecking=accept-new"

log(){ echo "$(date -Is) $*" >> "$LOG"; }
epoch(){ date +%s; }

app_hb_age_s(){ # seconds since the app heartbeat file was written; -1 absent/unreadable
  [ -s "$APP_HB_FILE" ] || { echo -1; return; }
  local mt; mt=$(stat -c %Y "$APP_HB_FILE" 2>/dev/null) || { echo -1; return; }
  [[ "$mt" =~ ^[0-9]+$ ]] || { echo -1; return; }
  echo $(( $(epoch) - mt ))
}

app_hb_fresh(){ # rc 0 = app heartbeat mtime within APP_HB_MAX_AGE
  local age; age=$(app_hb_age_s)
  [ "$age" -ge 0 ] && [ "$age" -lt "$APP_HB_MAX_AGE" ]
}

phoneapp_ok(){ # consumer proof: phoneapp status endpoint on tailnet, then LAN
  timeout 6 curl -fsS -o /dev/null "http://$PHONE_TS:8000/status.json" 2>/dev/null && return 0
  timeout 6 curl -fsS -o /dev/null "http://$PHONE_LAN:8000/status.json" 2>/dev/null
}

tailnet_up(){
  local out
  out=$(timeout 8 tailscale ping -c 1 "$PHONE_TS" 2>/dev/null)
  case "$out" in *"pong from"*) return 0 ;; esac
  timeout 4 ping -c 1 -W 2 "$PHONE_TS" >/dev/null 2>&1
}

post_board_comment(){ # $1=card id, $2=text; rc 0 only when board-api accepts
  BOARD_API="$BOARD_API" ALERT_CARD="$1" ALERT_MSG="$2" python3 - <<'PY' >/dev/null 2>&1
import json, os, urllib.request
api = os.environ["BOARD_API"].rstrip("/")
body = {"id": os.environ["ALERT_CARD"], "from": "chaba", "text": os.environ["ALERT_MSG"]}
req = urllib.request.Request(api + "/comment", data=json.dumps(body).encode(),
                             headers={"Content-Type": "application/json"})
urllib.request.urlopen(req, timeout=12).read()
PY
}

refresh_tailnet_state(){
  local now; now=$(epoch)
  [ $((now - LAST_TS_CHECK)) -lt "$TS_CHECK_EVERY" ] && return 0
  LAST_TS_CHECK=$now
  if tailnet_up; then TS_UP=yes; else TS_UP=no; fi
}

write_status(){ # machine-readable status for board-api /phone-status (Chaba App)
  local now iso ep_safe fail_age outage_active alert_posted phoneapp_result phoneapp_at app_age tmp
  now=${1:-$(epoch)}
  iso=$(date -Is)
  ep_safe=$(printf '%s' "${EP:-}" | tr -cd 'A-Za-z0-9._:-')
  fail_age=0
  if [ "$SSH_FAIL_SINCE" != 0 ]; then fail_age=$((now - SSH_FAIL_SINCE)); fi
  outage_active=false
  if [ "$LAST_SSH" = fail ] && [ "$TS_UP" = yes ] && [ "$fail_age" -ge "$OUTAGE_ALERT_AFTER" ]; then
    outage_active=true
  fi
  alert_posted=false
  [ -f "$OUTAGE_FLAG" ] && alert_posted=true
  phoneapp_result=unknown
  phoneapp_at=0
  if [ -s "$PHONEAPP_RESFILE" ]; then
    phoneapp_at=$(awk 'NR==1 {print $1}' "$PHONEAPP_RESFILE" 2>/dev/null)
    phoneapp_result=$(awk 'NR==1 {print $2}' "$PHONEAPP_RESFILE" 2>/dev/null)
    [[ "$phoneapp_at" =~ ^[0-9]+$ ]] || phoneapp_at=0
    case "$phoneapp_result" in ok|fail) ;; *) phoneapp_result=unknown ;; esac
  fi
  tmp=$STATUS_FILE.tmp.$$
  app_age=$(app_hb_age_s)
  printf '%s\n' "{\"watchdog_version\":\"v3.12\",\"device\":\"chaba-phone\",\"updated_at\":$now,\"updated_at_iso\":\"$iso\",\"mode\":\"$MODE\",\"locked\":\"$LOCKED\",\"adb_endpoint\":\"$ep_safe\",\"ssh\":\"$LAST_SSH\",\"ssh_fail_since\":$SSH_FAIL_SINCE,\"ssh_fail_age_s\":$fail_age,\"tailnet_up\":\"$TS_UP\",\"outage_active\":$outage_active,\"outage_alerted\":$alert_posted,\"outage_alert_after_s\":$OUTAGE_ALERT_AFTER,\"phoneapp_post_recovery\":\"$phoneapp_result\",\"phoneapp_post_recovery_at\":$phoneapp_at,\"app_heartbeat_age_s\":$app_age}" > "$tmp" \
    && mv -f "$tmp" "$STATUS_FILE"
}

maybe_outage_alert(){
  # v3.12: while the app heartbeat suppresses pokes, ssh failing is the
  # EXPECTED steady state (Termux freezes on sleep; the app owns the
  # node via PhoneCmdAgent takeover). Not an outage — stay quiet.
  [ "${APP_SUPPRESS:-0}" = 1 ] && return 0
  [ "$LAST_SSH" = fail ] || { rm -f "$OUTAGE_FLAG"; return 0; }
  [ "$SSH_FAIL_SINCE" != 0 ] || return 0
  local now elapsed msg
  now=$(epoch); elapsed=$((now - SSH_FAIL_SINCE))
  [ "$elapsed" -ge "$OUTAGE_ALERT_AFTER" ] || return 0
  refresh_tailnet_state
  [ "$TS_UP" = yes ] || return 0
  [ -f "$OUTAGE_FLAG" ] && return 0
  [ $((now - OUTAGE_ALERT_LAST_TRY)) -lt 60 ] && return 0
  OUTAGE_ALERT_LAST_TRY=$now
  msg="chaba-phone outage alert: tailnet path is up but ssh :8022 has failed continuously for ${elapsed}s (>${OUTAGE_ALERT_AFTER}s). This matches the locked-reboot/FBE or Termux-down blind spot. Watchdog is still attempting recovery; check phone battery/unlock."
  if post_board_comment "$OUTAGE_ALERT_CARD" "$msg"; then
    echo "$now" > "$OUTAGE_FLAG"
    log "outage alert posted after ${elapsed}s ssh failure (tailnet_up=yes)"
  else
    log "outage alert post failed after ${elapsed}s ssh failure"
  fi
}

verify_phoneapp_async(){
  (
    sleep 10
    if phoneapp_ok; then
      echo "$(epoch) ok" > "$PHONEAPP_RESFILE.tmp.$BASHPID"
      mv -f "$PHONEAPP_RESFILE.tmp.$BASHPID" "$PHONEAPP_RESFILE"
      log "phoneapp consumer proof ok after ssh recovery"
    else
      echo "$(epoch) fail" > "$PHONEAPP_RESFILE.tmp.$BASHPID"
      mv -f "$PHONEAPP_RESFILE.tmp.$BASHPID" "$PHONEAPP_RESFILE"
      log "phoneapp consumer proof FAIL after ssh recovery"
    fi
  ) &
}

ssh_ok(){ # full dual-path probe (TS then LAN)
  timeout 12 ssh $SSHOPT tony@$PHONE_TS true 2>/dev/null && return 0
  timeout 12 ssh $SSHOPT tony@$PHONE_LAN true 2>/dev/null && return 0
  return 1
}

ssh_ok_ts(){ # tailnet-only quick probe (used by immunity test)
  timeout 10 ssh $SSHOPT tony@$PHONE_TS true 2>/dev/null
}

adb_state(){ timeout 8 "$ADB" -s "$1" get-state 2>/dev/null; }

try_ep(){ # $1=host:port — sets global EP + caches EPFILE on success
  [ -z "${1:-}" ] && return 1
  timeout 8 "$ADB" connect "$1" >/dev/null 2>&1
  [ "$(adb_state "$1")" = "device" ] || return 1
  EP=$1
  echo "$1" > "$EPFILE"
  return 0
}

scan_adb_port(){ # full 30000-50000 scan of tailnet IP (throttled by caller)
  python3 - "$PHONE_TS" <<'PY'
import asyncio, sys
async def probe(port, host):
    try:
        r,w = await asyncio.wait_for(asyncio.open_connection(host, port), 0.35)
        w.close()
        try: await w.wait_closed()
        except Exception: pass
        return port
    except Exception: return None
async def main():
    host = sys.argv[1]
    sem = asyncio.Semaphore(600)
    async def p(x):
        async with sem: return await probe(x, host)
    res = await asyncio.gather(*[p(x) for x in range(30000, 50000)])
    opens = [r for r in res if r]
    print(" ".join(map(str, opens[:8])))
asyncio.run(main())
PY
}

LAST_SCAN=0
discover(){
  local ep port line
  for ep in $(cat "$EPFILE" 2>/dev/null) "$PHONE_TS:5555" "$PHONE_LAN:5555"; do
    [ -n "$ep" ] && try_ep "$ep" && return 0
  done
  while read -r line; do
    ep=$(echo "$line" | awk '{print $NF}' | tr -d '[]')
    case "$ep" in *:* ) try_ep "$ep" && return 0 ;; esac
  done < <(timeout 10 "$ADB" mdns services 2>/dev/null | grep _adb-tls-connect)
  if [ $(( $(epoch) - LAST_SCAN )) -ge "$SCAN_EVERY" ]; then
    LAST_SCAN=$(epoch)
    for port in $(scan_adb_port); do
      try_ep "$PHONE_TS:$port" && return 0
    done
  fi
  return 1
}

adb_ok(){ timeout 8 "$ADB" -s "$EP" shell true >/dev/null 2>&1; }

# Termux 0.118.3 exposes the receiver at .filepicker.TermuxFileReceiverActivity;
# current upstream master renamed the alias to .app.api.file.FileShareReceiverActivity.
# 0x00010000 is Intent.FLAG_ACTIVITY_NO_ANIMATION.
NONFOCUS_THAW='am start -f 0x00010000 -a android.intent.action.SEND -t text/plain --es android.intent.extra.TEXT "http://127.0.0.1/" -n com.termux/.filepicker.TermuxFileReceiverActivity >/dev/null 2>&1 || am start -f 0x00010000 -a android.intent.action.SEND -t text/plain --es android.intent.extra.TEXT "http://127.0.0.1/" -n com.termux/.app.api.file.FileShareReceiverActivity >/dev/null 2>&1 || true'
FG_THAW='am start -n com.termux/.app.TermuxActivity >/dev/null 2>&1 || true'

# v3.8: FileReceiver thaws the node but leaves TermuxActivity frontmost.
# The generic HOME intent is shell-accessible even behind the secure keyguard
# (unlike KEYCODE_HOME) and was stress-tested for 44 poke/reset cycles with
# pid_5347+ssh+phoneapp staying healthy. Reset after every routine poke unless
# the phone is visibly in unlocked use; this leaves the launcher, not Termux,
# underneath the keyguard before the user wakes/unlocks it.
LAUNCHER_RESET='am start -f 0x10000000 -a android.intent.action.MAIN -c android.intent.category.HOME >/dev/null 2>&1 || true'
SAFE_LAUNCHER_RESET='A=$(dumpsys power | grep -m1 -o "mWakefulness=[A-Za-z]*" | cut -d= -f2); L=$(dumpsys window | grep -m1 -o "mDreamingLockscreen=[a-z]*" | cut -d= -f2); if [ "$A" != Awake ] || [ "$L" != false ]; then sleep 2; A=$(dumpsys power | grep -m1 -o "mWakefulness=[A-Za-z]*" | cut -d= -f2); L=$(dumpsys window | grep -m1 -o "mDreamingLockscreen=[a-z]*" | cut -d= -f2); if [ "$A" != Awake ] || [ "$L" != false ]; then '"$LAUNCHER_RESET"'; fi; fi'
NONFOCUS_THAW_RESET="$NONFOCUS_THAW; $SAFE_LAUNCHER_RESET"

# v3.9 widget thaw. A bootstrap helper is pushed to the phone at
# /data/local/tmp/chaba-termux-widget-thaw by adb push. It reads the token
# from a separate chmod-600 shell-local env file and verifies real shortcut
# execution through a stamp file. Keeping the token out of the helper and
# adb command lines avoids raw-logcat exposure and satisfies secret/logical
# separation. Runtime never reads or logs the token. `WIDGET=off` forces the
# v3.8 fallback. If the helper is missing, the token is stale, the shortcut
# does not execute, or the widget component is broken, the helper returns
# nonzero and the stress-tested FileReceiver+reset path runs immediately.
WIDGET_HELPER='sh /data/local/tmp/chaba-termux-widget-thaw'
if [ "${PHONE_WATCHDOG_WIDGET:-on}" != off ]; then
  WIDGET_THAW="if $WIDGET_HELPER >/dev/null 2>&1; then :; else $NONFOCUS_THAW; $SAFE_LAUNCHER_RESET; fi"
  ROUTINE_THAW="$WIDGET_THAW"
  THAW_MODE=widget-helper
else
  ROUTINE_THAW="$NONFOCUS_THAW_RESET"
  THAW_MODE=filereceiver-reset
fi

# v3.5 in-use gate, evaluated ON the phone inside the same adb shell call
# (one round-trip, atomic decision): skip the whole poke sequence only
# while the display is Awake AND the keyguard is dismissed — the state
# where CachedFreezer cannot engage and where a TermuxActivity start
# would be visible. Any query failure leaves A/L empty -> pokes fire
# (fail-safe toward keeping the node reachable).
INUSE_GATE='A=$(dumpsys power | grep -m1 -o "mWakefulness=[A-Za-z]*" | cut -d= -f2); L=$(dumpsys window | grep -m1 -o "mDreamingLockscreen=[a-z]*" | cut -d= -f2); if [ "$A" = Awake ] && [ "$L" = false ]; then exit 0; fi; '

wake_seq(){
  local cmd="input keyevent KEYCODE_WAKEUP; wm dismiss-keyguard; sleep 1; $ROUTINE_THAW"
  # daemon calls are gated like routine pokes; --once passes force for
  # manual-recovery certainty.
  [ "${1:-}" = force ] || cmd="$INUSE_GATE$cmd"
  timeout 8 "$ADB" -s "$EP" shell "$cmd" >/dev/null 2>&1 || true
}

poke(){
  timeout 8 "$ADB" -s "$EP" shell \
    "input keyevent KEYCODE_WAKEUP; sleep 1; $ROUTINE_THAW" \
    >/dev/null 2>&1
}

POKE_FLAG=$STATE/.phone-watchdog-poke-on
NONFOCUS_FLAG=$STATE/.phone-watchdog-nonfocus-on
POKE_FG_FLAG=$STATE/.phone-watchdog-poke-fg
SSHFAIL_FLAG=$STATE/.phone-watchdog-ssh-fail
POKE_SLEEP=${PHONE_WATCHDOG_POKE_SLEEP:-5}
[[ "$POKE_SLEEP" =~ ^[0-9]+$ ]] || POKE_SLEEP=5

poke_daemon(){ # dedicated poke loop — enabled via $POKE_FLAG/$NONFOCUS_FLAG, endpoint via $EPFILE
  # v3.2: re-establish the adb transport ourselves before each poke. The main
  # loop only reconnects inside discover() while EP=""; during endpoint flaps
  # pokes used to silently no-op for whole dead windows, letting the phone
  # slip into Asleep and re-freeze. `adb connect` is a cheap no-op when the
  # transport is already up.
  local last=0 ep now cmd elapsed
  while :; do
    now=$(epoch)
    if [ -f "$POKE_FLAG" ] || [ -f "$NONFOCUS_FLAG" ]; then
      ep=$(cat "$EPFILE" 2>/dev/null)
      [ -z "$ep" ] && ep="$PHONE_TS:5555"
      timeout 4 "$ADB" connect "$ep" >/dev/null 2>&1
      if [ $last -gt 0 ] && [ $((now - last)) -gt 9 ] && [ $((now - last)) -lt 90 ]; then
        log "poke gap $((now - last))s"
      fi
      cmd=""
      [ -f "$NONFOCUS_FLAG" ] && cmd="sleep 1; $ROUTINE_THAW"
      if [ -f "$POKE_FLAG" ]; then
        if [ -n "$cmd" ]; then
          cmd="input keyevent KEYCODE_WAKEUP; $cmd"
        else
          cmd="input keyevent KEYCODE_WAKEUP; sleep 1; $ROUTINE_THAW"
        fi
      fi
      if [ -f "$POKE_FG_FLAG" ]; then
        cmd="$cmd; $FG_THAW"
      fi
      # v3.5: skip pokes while the phone is in active unlocked use — an
      # Awake+unlocked device cannot be CachedFreezer-frozen, and any
      # fallback/escalation activity there would be visible. ssh-fail
      # bypasses the gate: a degraded node pokes regardless.
      if [ -n "$cmd" ] && [ ! -f "$SSHFAIL_FLAG" ] && [ ! -f "$POKE_FG_FLAG" ]; then
        cmd="$INUSE_GATE$cmd"
      fi
      if timeout 8 "$ADB" -s "$ep" shell "$cmd" >/dev/null 2>&1; then
        last=$now
      fi
    else
      last=0
    fi
    # v3.8/v3.9: locked reset/fallback and widget wake delay add time inside
    # the adb shell call. Treat POKE_SLEEP as cadence, not extra idle time, so
    # the poke period stays below the secure-keyguard ~10s screen-off override.
    elapsed=$(( $(epoch) - now ))
    if [ "$elapsed" -lt "$POKE_SLEEP" ]; then
      sleep $((POKE_SLEEP - elapsed))
    fi
  done
}

keyguard_locked(){ # rc 0 = keyguard showing (locked), 1 = unlocked or query failed
  local out
  out=$(timeout 10 "$ADB" -s "$EP" shell 'dumpsys window | grep -m1 mDreamingLockscreen=' 2>/dev/null)
  case "$out" in *true*) return 0 ;; *) return 1 ;; esac
}

LAST_STARTALL=0
ensure_url_opener(){ # create only when absent; never overwrite a user-configured opener
  timeout 15 ssh $SSHOPT tony@$PHONE_TS 'mkdir -p "$HOME/bin"; [ -e "$HOME/bin/termux-url-opener" ] || { printf "%s\n" "#!/data/data/com.termux/files/usr/bin/sh" "exit 0" > "$HOME/bin/termux-url-opener" && chmod 700 "$HOME/bin/termux-url-opener"; }' >/dev/null 2>&1 || \
  timeout 15 ssh $SSHOPT tony@$PHONE_LAN 'mkdir -p "$HOME/bin"; [ -e "$HOME/bin/termux-url-opener" ] || { printf "%s\n" "#!/data/data/com.termux/files/usr/bin/sh" "exit 0" > "$HOME/bin/termux-url-opener" && chmod 700 "$HOME/bin/termux-url-opener"; }' >/dev/null 2>&1 || true
}

maybe_startall(){ # force=$1 bypass cooldown
  local now; now=$(epoch)
  [ "${1:-}" != force ] && [ $((now - LAST_STARTALL)) -lt 120 ] && return 0
  LAST_STARTALL=$now
  log "ssh recovered - running start-all.sh on phone"
  timeout 40 ssh $SSHOPT tony@$PHONE_TS 'bash ~/start-all.sh' >/dev/null 2>&1 || \
  timeout 40 ssh $SSHOPT tony@$PHONE_LAN 'bash ~/start-all.sh' >/dev/null 2>&1 || true
}

LAST_TYPEALL=0
typeall_inject(){ # v3.11 deadlock breaker — see header notes
  LAST_TYPEALL=$(epoch)
  log "ssh outage - injecting 'bash ~/start-all.sh' into Termux terminal via adb"
  # Foreground Termux, give the session time to reach a shell prompt, then
  # type the command. start-all.sh is idempotent so repeats are harmless.
  # Caveat: if a human is mid-keystroke in the Termux terminal the text can
  # interleave — rate-limited by TYPEALL_EVERY and only fires during a
  # sustained ssh outage, where a stray idempotent command is acceptable.
  timeout 20 "$ADB" -s "$EP" shell \
    'am start -n com.termux/.app.TermuxActivity >/dev/null 2>&1; sleep 6; input text "bash%s~/start-all.sh"; input keyevent 66; sleep 2; am start -f 0x10000000 -a android.intent.action.MAIN -c android.intent.category.HOME >/dev/null 2>&1 || true' \
    >/dev/null 2>&1 || true
}

# ---------- manual alert-path test ----------
if [ "${1:-}" = "--test-alert" ]; then
  TEST_MSG="chaba-phone watchdog test alert: board-api alerting path verification only; no outage is active."
  if post_board_comment "$OUTAGE_ALERT_CARD" "$TEST_MSG"; then
    echo "test alert posted to $OUTAGE_ALERT_CARD"
    log "test alert posted to $OUTAGE_ALERT_CARD"
    exit 0
  fi
  echo "test alert failed" >&2
  log "test alert failed"
  exit 1
fi

# ---------- single-shot mode (manual recovery / ops) ----------
if [ "${1:-}" = "--once" ]; then
  HOLD=${PHONE_WATCHDOG_ONCE_HOLD:-120}
  ssh_ok && { log "--once: ssh already ok"; exit 0; }
  log "--once: ssh unreachable - adb wake"
  "$ADB" start-server >/dev/null 2>&1
  discover || { log "--once: no adb endpoint"; exit 1; }
  log "--once: adb up via $EP - waking"
  wake_seq force
  # Manual recovery favors certainty over focus preservation; the daemon's
  # automatic path only uses this after sustained ssh failure.
  if [ "${PHONE_WATCHDOG_ONCE_FOREGROUND:-1}" = 1 ]; then
    timeout 8 "$ADB" -s "$EP" shell "$FG_THAW" >/dev/null 2>&1 || true
  fi
  end=$(( $(epoch) + HOLD ))
  while [ $(epoch) -lt $end ]; do
    ssh_ok && { maybe_startall force; log "--once: recovered"; exit 0; }
    poke
    sleep 5
  done
  log "--once: no recovery in ${HOLD}s"
  exit 1
fi

# ---------- daemon mode ----------
exec 9>"$STATE/phone-watchdog.lock"
flock -n 9 || { log "another watchdog instance holds the lock - exiting"; exit 0; }

MODE=guard
EP=""
LOCKED=yes            # assume locked until first check says otherwise
LAST_DISCOVER=0
LAST_SCAN=0
LAST_SSH_PROBE=0      # last probe LAUNCH time
PROBE_PID=""
PROBE_START=0
LAST_SSH=fail
SSH_FAIL_SINCE=$(epoch)
NEXT_TEST=0
TEST_UNTIL=0
TEST_SAW_ASLEEP=0
TEST_SAW_LOCKED=0
TICKN=0
POKE_PID=""

cleanup(){
  [ -n "$PROBE_PID" ] && kill "$PROBE_PID" 2>/dev/null
  [ -n "$POKE_PID" ] && kill "$POKE_PID" 2>/dev/null
  log "watchdog stopping (signal)"
  exit 0
}
trap cleanup TERM INT

# async ssh probe -> writes ok|fail to RESFILE when done
do_probe(){ # $1 = ts|full
  [ -n "$PROBE_PID" ] && kill -0 "$PROBE_PID" 2>/dev/null && return 0
  rm -f "$RESFILE"
  local q=${1:-full}
  (
    if [ "$q" = ts ]; then ssh_ok_ts; else ssh_ok; fi
    if [ $? -eq 0 ]; then echo ok > "$RESFILE"; else echo fail > "$RESFILE"; fi
  ) &
  PROBE_PID=$!
  PROBE_START=$(epoch)
}

reap_probe(){ # collect finished probe -> sets global RES (ok|fail|"")
  RES=""
  if [ -s "$RESFILE" ]; then RES=$(cat "$RESFILE"); rm -f "$RESFILE"; fi
  if [ -n "$PROBE_PID" ] && ! kill -0 "$PROBE_PID" 2>/dev/null; then PROBE_PID=""; fi
  # stuck probe (>120s) — kill it, treat as fail
  if [ -n "$PROBE_PID" ] && [ -z "$RES" ] && [ $(( $(epoch) - PROBE_START )) -gt 120 ]; then
    kill "$PROBE_PID" 2>/dev/null; PROBE_PID=""; RES=fail
    log "ssh probe stuck >120s - killed, counted as fail"
  fi
}

"$ADB" start-server >/dev/null 2>&1
rm -f "$RESFILE" "$POKE_FLAG" "$NONFOCUS_FLAG" "$POKE_FG_FLAG" "$SSHFAIL_FLAG"
poke_daemon &
POKE_PID=$!
NEXT_TEST=$(( $(epoch) + 300 ))
log "v3.12 daemon start (tick=${TICK}s poke_sleep=${POKE_SLEEP}s ssh_every=${SSH_EVERY}s probe_every=${PROBE_EVERY}s test_every=${TEST_EVERY}s test_secs=${TEST_SECS}s fg_after=${FG_AFTER}s typeall_after=${TYPEALL_AFTER}s typeall_every=${TYPEALL_EVERY}s inuse_gate=on routine_thaw=${THAW_MODE} probe_default=off immunity_test=${IMMUNITY_TEST} outage_alert_after=${OUTAGE_ALERT_AFTER}s outage_alert_card=${OUTAGE_ALERT_CARD} app_hb_max_age=${APP_HB_MAX_AGE}s app_poke_hold=${APP_POKE_HOLD}s)"
refresh_tailnet_state
write_status "$(epoch)"

while :; do
  TICKN=$((TICKN+1)); NOW=$(epoch)

  # --- adb endpoint + pokes (fast ops only; never blocked by ssh) ---
  if [ -z "$EP" ]; then
    if [ $((NOW - LAST_DISCOVER)) -ge 15 ]; then
      LAST_DISCOVER=$NOW
      if discover; then
        log "adb up via $EP - wake sequence"
        # v3.12: while the app heartbeat is the active keepalive, skip
        # the wake/thaw poke on rediscovery (unless a poke hold is on).
        if app_hb_fresh && [ "$NOW" -ge "$APP_POKE_HOLD_UNTIL" ]; then
          log "adb up via $EP - app heartbeat fresh, wake skipped"
        else
          wake_seq
        fi
      fi
    fi
  elif [ "$MODE" = guard ]; then
    if [ -n "$EP" ] && [ $((TICKN % 5)) -eq 0 ]; then
      if keyguard_locked; then LOCKED=yes; else LOCKED=no; fi
      adb_ok || { log "adb endpoint $EP dead"; EP=""; }
    fi
  elif [ $((TICKN % 5)) -eq 0 ]; then
    adb_ok || { log "adb endpoint $EP dead"; EP=""; }
  fi

  # dedicated poke daemon on/off — flag files gate the background loop so
  # main-loop stalls can never stretch poke-to-poke past the 10s override.
  # v3.2: gate on EPFILE (last known endpoint) not live EP — the poke
  # daemon re-connects the transport itself, so pokes must keep firing
  # through main-loop EP="" dead windows or the phone re-freezes between
  # discovers. v3.5: the daemon additionally applies INUSE_GATE inside the
  # adb shell call — pokes are skipped while the phone is Awake+unlocked
  # (active use, where CachedFreezer cannot engage and the receiver poke's
  # TermuxActivity side-effect would be visible), unless SSHFAIL_FLAG is
  # set (ssh already failing -> poke regardless).
  # v3.12: Chaba App heartbeat suppression. Fresh app heartbeat (<
  # APP_HB_MAX_AGE) means the app's own FGS is the keepalive — skip all
  # GUARD poke flags (incl. the FG escalation and typeall inject below).
  # APP_POKE_HOLD_UNTIL keeps pokes on for APP_POKE_HOLD s after any ssh
  # failure so a freeze->fail->thaw cycle cannot flap the suppression.
  APP_SUPPRESS=0
  if app_hb_fresh && [ "$NOW" -ge "$APP_POKE_HOLD_UNTIL" ]; then
    APP_SUPPRESS=1
    rm -f "$NONFOCUS_FLAG" "$POKE_FLAG" "$POKE_FG_FLAG"
  else
    if [ "$MODE" = guard ] && [ -s "$EPFILE" ]; then
      touch "$NONFOCUS_FLAG"
    else
      rm -f "$NONFOCUS_FLAG"
    fi
    if [ "$MODE" = guard ] && [ -s "$EPFILE" ] && { [ "$LOCKED" != no ] || [ "$LAST_SSH" = fail ]; }; then
      touch "$POKE_FLAG"
    else
      rm -f "$POKE_FLAG"
    fi
  fi

  # heartbeat every ~5min
  if [ $((TICKN % 50)) -eq 0 ]; then
    log "heartbeat tick=${TICKN} mode=${MODE} locked=${LOCKED} ssh=${LAST_SSH} ep=${EP:-none} app_suppress=${APP_SUPPRESS} app_hb_age=$(app_hb_age_s)"
  fi

  # --- wakefulness/lock sampling during immunity test ---
  if [ "$MODE" = test ] && [ -n "$EP" ] && [ $((TICKN % 2)) -eq 0 ]; then
    out=$(timeout 12 "$ADB" -s "$EP" shell \
      'dumpsys power | grep -m1 mWakefulness=; dumpsys window | grep -m1 mDreamingLockscreen=' \
      2>/dev/null)
    case "$out" in *mWakefulness=Asleep*) TEST_SAW_ASLEEP=1 ;; esac
    case "$out" in *mDreamingLockscreen=true*) TEST_SAW_LOCKED=1 ;; esac
  fi

  # --- async ssh probe: collect result, then maybe launch next ---
  reap_probe
  if [ -n "$RES" ]; then
    S=$RES
    if [ "$S" != "$LAST_SSH" ]; then
      PREV_SSH=$LAST_SSH
      log "ssh ${PREV_SSH}->${S} (mode=${MODE})"
      LAST_SSH=$S
      if [ "$S" = ok ] && [ "$PREV_SSH" = fail ]; then
        # Clear bypass/escalation before the blocking recovery steps below;
        # otherwise poke_daemon keeps stealing focus while start-all runs.
        rm -f "$POKE_FG_FLAG" "$SSHFAIL_FLAG"
        ensure_url_opener
        maybe_startall
        verify_phoneapp_async
      fi
    fi
    if [ "$S" = ok ]; then
      SSH_FAIL_SINCE=0
      rm -f "$OUTAGE_FLAG"
    else
      [ "$SSH_FAIL_SINCE" = 0 ] && SSH_FAIL_SINCE=$NOW
      # v3.12: every failed probe refreshes the poke hold — suppression
      # re-engages only APP_POKE_HOLD s after the LAST ssh failure, so a
      # continuing outage can't let a stale hold expire mid-freeze.
      APP_POKE_HOLD_UNTIL=$((NOW + APP_POKE_HOLD))
    fi
    case "$MODE" in
      guard)
        if [ "$IMMUNITY_TEST" = on ] && [ $((NOW - NEXT_TEST)) -ge 0 ]; then
          if [ "$LAST_SSH" = ok ]; then
            # Receiver pokes are transient rather than a persistent exemption,
            # but still drain one in-flight adb connect+shell call (4s + 6s,
            # plus margin) so the paused window measures the phone's native
            # freezer behavior rather than a poke racing the mode transition.
            rm -f "$POKE_FLAG" "$NONFOCUS_FLAG" "$POKE_FG_FLAG"
            sleep 11
            MODE=test; TEST_UNTIL=$(( $(epoch) + TEST_SECS )); TEST_SAW_ASLEEP=0; TEST_SAW_LOCKED=0
            log "immunity test: receiver pokes paused for ${TEST_SECS}s"
          else
            # v3.2: never pause pokes during an active ssh outage — the test
            # guarantees a freeze, which is exactly what we are fighting.
            # Defer the next test instead of running it into the outage.
            NEXT_TEST=$((NOW+TEST_EVERY))
          fi
        fi ;;
      test)
        if [ "$S" = fail ]; then
          MODE=guard; NEXT_TEST=$((NOW+TEST_EVERY)); LOCKED=yes
          log "immunity test aborted (ssh dropped) - guard resumes"
        elif [ $((NOW - TEST_UNTIL)) -ge 0 ]; then
          if [ "$TEST_SAW_ASLEEP" = 1 ] && [ "$TEST_SAW_LOCKED" = 1 ]; then
            MODE=probe
            log "IMMUNE: ssh survived Asleep+locked - probe-only mode, pokes stopped"
          else
            MODE=guard; NEXT_TEST=$((NOW+600))
            log "test inconclusive (asleep=${TEST_SAW_ASLEEP} locked=${TEST_SAW_LOCKED}) - guard, retest in 10m"
          fi
        fi ;;
      probe)
        if [ "$S" = fail ]; then
          MODE=guard; NEXT_TEST=$((NOW+TEST_EVERY)); LOCKED=yes
          log "probe-mode ssh failed - guard pokes resume"
        fi ;;
    esac
  fi

  # v3.5: ssh-fail flag bypasses the poke_daemon in-use gate — while the
  # last probe failed we poke unconditionally (a degraded node cannot
  # afford focus-preserving skips). Cleared the moment ssh recovers.
  if [ "$LAST_SSH" = fail ]; then
    touch "$SSHFAIL_FLAG"
  else
    rm -f "$SSHFAIL_FLAG"
  fi

  # OPS-3050: alerting/status only. This never changes poke/thaw policy;
  # it reports the tailnet-up/Termux-down blind spot once per outage.
  maybe_outage_alert
  if [ $((TICKN % 5)) -eq 0 ]; then refresh_tailnet_state; write_status "$NOW"; fi

  # v3.4: routine pokes do not move focus. Escalate to TermuxActivity only
  # after ssh stays down long enough to show receiver-activity pokes are not
  # holding the freezer; clear the escalation as soon as ssh recovers.
  if [ "$APP_SUPPRESS" != 1 ] && [ "$MODE" = guard ] && [ "$LAST_SSH" = fail ] && [ "$SSH_FAIL_SINCE" != 0 ] && [ $((NOW - SSH_FAIL_SINCE)) -ge "$FG_AFTER" ]; then
    if [ ! -f "$POKE_FG_FLAG" ]; then
      log "ssh fail $((NOW - SSH_FAIL_SINCE))s - enabling Termux foreground escalation"
    fi
    touch "$POKE_FG_FLAG"
  else
    rm -f "$POKE_FG_FLAG"
  fi

  # v3.11: deadlock breaker. Sustained ssh failure + live adb endpoint means
  # Termux is likely DEAD (post-reboot/FBE or force-stop), not frozen: the
  # FG escalation foregrounds TermuxActivity but nothing runs start-all.sh
  # inside the new session, so sshd never returns and maybe_startall can
  # never fire — chicken-and-egg. Inject the command into the terminal
  # directly. Verified live 2026-12-23: this exact sequence revived the
  # full stack in <60s after a post-reboot dead window.
  if [ "$APP_SUPPRESS" != 1 ] && [ "$MODE" = guard ] && [ -n "$EP" ] && [ "$LAST_SSH" = fail ] && [ "$SSH_FAIL_SINCE" != 0 ] && [ $((NOW - SSH_FAIL_SINCE)) -ge "$TYPEALL_AFTER" ] && [ $((NOW - LAST_TYPEALL)) -ge "$TYPEALL_EVERY" ]; then
    typeall_inject
  fi

  IV=$SSH_EVERY
  [ "$MODE" = test ] && IV=8
  [ "$MODE" = probe ] && IV=$PROBE_EVERY
  if [ -z "$PROBE_PID" ] && [ $((NOW - LAST_SSH_PROBE)) -ge "$IV" ]; then
    LAST_SSH_PROBE=$NOW
    if [ "$MODE" = test ]; then do_probe ts; else do_probe full; fi
  fi

  sleep "$TICK"
done
