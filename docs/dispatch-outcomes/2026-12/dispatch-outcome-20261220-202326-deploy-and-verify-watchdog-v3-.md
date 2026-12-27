# Dispatch outcome — deploy-and-verify-watchdog-v3- attempt 2 (phone-watchdog-v34-deploy-verify)

## Result: v3.4 confirmed deployed + healthy on idc03; deliverable landed via cherry-pick of attempt-1's commit

Attempt-1 (dispatch 20261220-202017) was declared dead by merge-sweep at
20:21 but was still running — it completed the install at 20:22, ran a
9.5-min consumer window, and committed the jobs record + its outcome doc
at 20:34 (`f4efb5423b0` on `dispatch/20261220-202017-…`). This attempt
independently re-verified live state, ran a second ~10-min consumer
window with deeper logcat/usagestats forensics, and cherry-picked that
commit onto this branch (`e0a4ebdd5c0`) so the deliverable merges with
this dispatch.

- Source: PR #392 head `8440077aa8dc8ef057612ac2ec1df21c8a6fb281`
  (re-fetched, unchanged); `scripts/host/idc03/phone-watchdog.sh`
  sha256 `c88db624f392ff64d028b6348101c662d002a9d3e1853ef3e270f0fded77752d`.
- Live: `idc03:~/.local/bin/phone-watchdog.sh` sha256 = source
  (c88db624…), mode 775; backup
  `phone-watchdog.sh.bak-v32-20261220-202226` sha256 `1e2ecb8d…` (v3.2).
- `v3.4 daemon start` in `~/.local/state/phone-watchdog.log` 20:22:36;
  service + timer active; nonfocus pokes ~5.3s cadence confirmed in
  usagestats (receiver RESUMED→PAUSED→prior-app RESUMED each cycle).
- ssh `-i ~/.ssh/id_ed25519_phone -p 8022 tony@100.92.65.6 true` ok on
  every sample both windows; one ~62s fail 20:40:45→20:41:47 during the
  scheduled immunity-test poke pause — self-recovered, < FG_AFTER(120s),
  `POKE_FG_FLAG` never existed.
- cgroup.freeze uid_10218 (pid_5347): 0 on all my samples; attempt-1 saw
  brief [1,0] refreeze blips clearing within ~5s (expected flap pattern).
- termux-url-opener: `/data/data/com.termux/files/home/bin/
  termux-url-opener` mode 700 no-op (`exit 0`) intact, not overwritten.

## Focus forensics (attempt-2 addition)

mCurrentFocus showed `com.termux/.app.TermuxActivity` at 20:31:02,
20:34:41, ~20:36, ~20:40 — initially flagged, then cleared by evidence:
usagestats shows each poke only ever resumes the sub-second
TermuxFileReceiverActivity; TermuxActivity stable-resumes coincide with
demonstrated user input (wm_new_intent to existing task 332/335,
pointer interactions, startExistingRecents, a Chrome WebAPK launch).
Tony was hands-on throughout (rapid Devin↔Termux↔Settings↔Launcher↔
Chrome switching). No v3.4 path can start TermuxActivity while ssh=ok —
FG_THAW requires POKE_FG_FLAG which requires ssh fail ≥120s, never met.

OPEN: Tony reported "Termux issue is back" ~20:35 (card comms 20:37,
posted by attempt-1's still-live session). If he means TermuxActivity
self-foregrounding, forensics found no mechanism — likely he means
something else (Termux session/sshd/IME churn). Needs his clarification;
not a rollback trigger (no startup failure, no reachability regression).

Jobs record: `docs/ssot/jobs/infrastructure/2026-12-20-phone-watchdog-v34-deploy.yml`
(includes `attempt2_addendum_2026_12_20_2045_ict`).

Rollback: not triggered. Backup retained on idc03 (see jobs record).

spec_coverage:
  - item: "1. Fetch PR branch, record sha256 of source file"
    status: done
    note: "head 8440077aa8d re-verified; sha256 c88db624… recorded"
  - item: "2. Backup on idc03 + record path/old sha256"
    status: done
    note: "bak-v32-20261220-202226 sha256 1e2ecb8d… verified"
  - item: "3. Install v3.4, exec mode, bash -n, restart only phone-watchdog.service"
    status: done
    note: "attempt-1 executed at 20:22; re-verified installed copy == source, service restarted once"
  - item: "4. Producer verification: service+timer active, v3.4 daemon start, sha256 match"
    status: done
    note: "all confirmed independently"
  - item: "5. Consumer verification 5-10min: freeze recovers ~5s, ssh ok through sleep cycle, no TermuxActivity focus steal"
    status: done
    note: "two windows (~9.5min + ~10min) during active phone use; ssh ok throughout; freeze 0/flap-clear; focus events proven user-driven via usagestats/logcat; deliberate KEYCODE_SLEEP skipped per spec's safety clause"
  - item: "6. termux-url-opener exists/executable, do not overwrite"
    status: done
    note: "mode 700 no-op verified twice"
  - item: "7. Rollback on failure / leave deployed on success"
    status: done
    note: "no failure — v3.4 left deployed; backup retained"
  - item: "8. Post evidence + jobs record + phone-node-chaba comms"
    status: done
    note: "jobs record committed (cherry-picked attempt-1 commit + addendum); comms posted to both cards"

lessons:
  - "merge-sweep's 'no longer active' liveness check can kill a dispatch that is still working — attempt-1 committed its deliverable 13min after being swept; always check `git branch -a --contains`/recent commits for a sibling dispatch branch before re-doing deploy-verify work."
  - "usagestats (`dumpsys usagestats`) is the decisive focus-steal oracle on MagicOS: it separates sub-second receiver poke transients from real task switches, and correlates with wm_new_intent/pointer events in logcat."
  - "v3.4's routine poke can NEVER start TermuxActivity — POKE_FG_FLAG requires ssh fail ≥FG_AFTER(120s); check flag files + watchdog log before attributing TermuxActivity focus to the watchdog."
  - "Immunity test pauses pokes ~120s on schedule (first ~5min after daemon start, then every ~30min) — ssh blips inside that window are expected; correlate with 'immunity test' log lines."
  - "Card comms text is truncated ~300 chars — put long evidence in jobs records/outcome docs, keep comms short."
