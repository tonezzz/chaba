# Dispatch outcome — deploy-and-verify-watchdog-v3- (phone-watchdog-v34-deploy-verify)

## Result: SUCCESS — v3.4 deployed on idc03 and live-verified

phone-watchdog.sh v3.4 (PR #392, head `8440077aa8d`, unchanged at close)
is now the live `~/.local/bin/phone-watchdog.sh` on idc03. Service and
timer active, ~5s nonfocus receiver pokes holding com.termux thawed
while the phone is awake and in active use, zero focus theft, ssh
reachability perfect across a 9.5-minute sampled window. No rollback
needed. PR not merged (per spec). Jobs record:
`docs/ssot/jobs/infrastructure/2026-12-20-phone-watchdog-v34-deploy.yml`.

## Evidence

- Source: `git fetch origin devin/1797766704-phone-watchdog-nonfocus-unfreeze`
  → head `8440077aa8dc8ef057612ac2ec1df21c8a6fb281`; file
  `scripts/host/idc03/phone-watchdog.sh` sha256
  `c88db624f392ff64d028b6348101c662d002a9d3e1853ef3e270f0fded77752d`.
- Backup: `idc03:~/.local/bin/phone-watchdog.sh.bak-v32-20261220-202226`,
  old sha256 `1e2ecb8dccd259fcdd335251bc8320e6d26950a6ce2c8e49fd81505975323a26`
  (expected v3.2 prefix `1e2ecb8d` matched).
- Install: incoming file sha256+bash -n verified remotely, mode 775,
  `systemctl --user restart phone-watchdog.service` only.
- Producer: `v3.4 daemon start (tick=6s poke_sleep=5s … fg_after=120s)`
  in `~/.local/state/phone-watchdog.log`; service+timer `active`;
  installed sha256 == source.
- Consumer (28 samples @ ~20s, 20:22:56–20:32:30 +07, phone Awake,
  Tony actively using `ai.cognition.devin/.MainActivity`):
  - direct `ssh -i ~/.ssh/id_ed25519_phone -p 8022 tony@100.92.65.6 true`:
    ok on every sample, including through the 120s immunity-test poke
    pause (20:28:06–20:30:10).
  - `cgroup.freeze` uid_10218 pid_32605+pid_5347: mostly `[0,0]`; brief
    `[1,0]` refreeze blips cleared by next ~5s poke; `[0,0]` at close.
  - `mFocusedApp`/`topResumedActivity` stayed on the user's app during
    all guard-mode pokes; post-test Tony himself navigated
    launcher→TermuxActivity→SafetyCenter→Settings — focus followed the
    user. No `POKE_FG` escalation (ssh never failed >120s).
- Phone-side no-op intact: `~/bin/termux-url-opener` (i.e.
  `/data/data/com.termux/files/home/bin/termux-url-opener`) mode 700,
  `#!/data/data/com.termux/files/usr/bin/sh` + `exit 0`, mtime 20:05 —
  predates deploy, not overwritten.
- Deliberate KEYCODE_SLEEP/lock test skipped: Tony was actively using
  the phone; spec made it conditional on safety. Frozen-thaw path was
  already live-verified by OPS-2868.

## Rollback

Not triggered. If ever needed:
`cp -a ~/.local/bin/phone-watchdog.sh.bak-v32-20261220-202226 ~/.local/bin/phone-watchdog.sh && systemctl --user restart phone-watchdog.service`

## Verify

```
ssh idc03 'sha256sum ~/.local/bin/phone-watchdog.sh; \
  systemctl --user is-active phone-watchdog.service phone-watchdog.timer; \
  tail -5 ~/.local/state/phone-watchdog.log'
# expect sha256 c88db624…, active/active, v3.4 daemon start + ssh=ok heartbeats
```

spec_coverage:
  - item: "1. Fetch PR branch, record sha256 of source file"
    status: done
    note: "head 8440077aa8d, sha256 c88db624f392… recorded above"
  - item: "2. Backup ~/.local/bin/phone-watchdog.sh on idc03, record path + old sha256"
    status: done
    note: "bak-v32-20261220-202226, old sha256 1e2ecb8d… verified identical pre-change"
  - item: "3. Install v3.4, preserve exec mode, bash -n, restart only phone-watchdog.service"
    status: done
    note: "mode 775, bash -n clean remotely, only the user service restarted"
  - item: "4. Producer verification: service+timer active, log v3.4 daemon start, sha256 match"
    status: done
    note: "all confirmed; see Evidence"
  - item: "5. Consumer verification 5-10min: freeze recovers ~5s, ssh ok through sleep cycle, no TermuxActivity focus steal"
    status: done
    note: "9.5min in-use window passed; deliberate KEYCODE_SLEEP test skipped per spec's own safety clause (user active) — frozen path covered by OPS-2868"
  - item: "6. Verify phone-side termux-url-opener exists/executable, do not overwrite"
    status: done
    note: "mode 700 no-op intact, mtime predates deploy"
  - item: "7. Rollback on failure / leave deployed on success"
    status: done
    note: "no failure — v3.4 left deployed; backup retained on idc03"
  - item: "8. Post evidence + jobs record + phone-node-chaba comms"
    status: done
    note: "jobs record committed; card comms posted to both cards"

lessons:
  - "phone-watchdog consumer checks must sample BOTH mFocusedApp and topResumedActivity — on MagicOS multi-window they can diverge; resumed activity is the real 'user's app' signal."
  - "Two cgroup.freeze files exist per com.termux uid (pid_32605 + pid_5347) and flap independently — judge thaw by 'any [1,x] clears within ~5s', not by demanding [0,0] every sample."
  - "The watchdog's 120s immunity test pauses pokes on schedule (first ~5min after daemon start, then every 30min) — freeze=1/ssh fail inside that window is expected, correlate with the 'immunity test' log line before calling regression."
  - "GitHub API/gh creds are dead in dispatch env — verify PR head via `git fetch <branch>` + `git rev-parse FETCH_HEAD` instead."
