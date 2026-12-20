# Dispatch outcome — phone-watchdog-v34-termux-flash-regression-spec-gap (OPS-2879)

Date: 2026-12-20 · Runner: con01 · Branch: `dispatch/20261220-212607-remainder-of-phone-watchdog-v3`

## What happened

The single uncovered spec item was conditional: **"If Tony says the
Honor App launch manual exemption is now enabled, verify
mExemptPkgList / adjust watchdog to probe mode."**

Verified the precondition directly instead of waiting on the board
answer — Tony has NOT enabled it:

- Parent card request `v3-5-in-use-gate-…-2dac33` still `status: open`
  (checked via board-api 21:27 +07); no answer on either card.
- Live dump via idc03 adb (`~/platform-tools/adb -s 100.92.65.6:5555
  shell "dumpsys powergenius -a"`, 21:28 +07): `com.termux` is **absent**
  from `mExemptPkgList` — the Honor "App launch: manage manually" DB
  that CachedFreezerManager consults. (It does appear in
  mNeverOptimizeApps/mStandbyUnprotectedApps/uidAudioInfo — different
  lists, not the freezer exemption.) Full list preserved in the job yml.
- Watchdog healthy meanwhile: v3.5 `inuse_gate=on`, `mode=guard
  locked=no ssh=ok` — pokes correctly suppressed while the phone is in
  use; only known brief ssh flaps, all self-recovered.

Since the "if" branch cannot trigger, no watchdog adjustment was made —
and none was landable from this branch anyway: the v3.5 source lives
only on the unmerged PR #392 branch (`devin/1797766704-phone-watchdog-
nonfocus-unfreeze`); master's copy is still v3.2, and pushing to the PR
branch was not authorized by this spec.

## Deliverables

- `docs/ssot/jobs/infrastructure/2026-12-20-phone-watchdog-v36-exempt-
  probe-mode.yml` — full runbook: verification evidence, Tony's exact UI
  step, a ready-to-apply v3.6 patch (periodic `mExemptPkgList` check →
  auto probe-mode, element-exact grep **verified live** against the
  phone: `com.termux`→absent rc=1, `com.hihonor.id`→match), deploy +
  rollback steps, and the no-code alternative (built-in immunity test
  reaches probe mode by itself once exemption lands, just slower).
- Board request `spec-item-2-is-blocked-on-the-honor-exem-704cb3` raised
  on this card with clickable options — holds the card in review until
  Tony acts, same mechanism that held the parent.
- Card comms with progress + evidence.

## How to verify

- `dumpsys powergenius -a | grep mExemptPkgList` on the phone (via
  idc03 adb — tony-omen's adb key is currently `unauthorized`) —
  `com.termux` absent = exemption not done.
- idc03: `tail ~/.local/state/phone-watchdog.log` → `v3.5 daemon start
  … inuse_gate=on`, `mode=guard`, `ssh=ok`.
- When Tony toggles the setting: re-dump, confirm `com.termux` in
  mExemptPkgList (or note which list gains it), then apply the v3.6
  patch per the job yml — probe mode then engages within ≤300s
  automatically.

## Residual / open

- Item 2 completes only after Tony's UI step; request is open on this
  card (and the identical one on the parent).
- v3.5 residual stands until then: TermuxActivity can be left frontmost
  after asleep-pokes → unlock may land on Termux once per sleep cycle.
- Follow-up dispatch triggered by Tony's answer should apply v3.6 (or
  confirm immunity-test auto-probe) and live-verify zero pokes across a
  sleep cycle.

spec_coverage:
  - item: "2. If Tony says Honor exemption enabled, verify mExemptPkgList / adjust watchdog to probe mode"
    status: not-done
    note: "Precondition unmet — verified live 21:28 +07 com.termux still absent from powergenius mExemptPkgList; Tony has not answered either card's request. Blocked on UI-only step; request spec-item-2-…-704cb3 raised on this card; v3.6 probe-mode runbook written and its exempt_now check verified live."

lessons:
  - "dumpsys powergenius -a contains com.termux in several lists (mNeverOptimizeApps, mStandbyUnprotectedApps, uidAudioInfo) — only mExemptPkgList is the CachedFreezer 'App launch' exemption; grep the exact list line, never the whole dump."
  - "adb key auth is per-host: tony-omen's key went 'unauthorized' for the phone while idc03's stayed 'device' — route all phone adb through idc03 ~/platform-tools/adb."
  - "Element-exact list matching over adb needs tr -d '\\r' (adb shell emits CRLF) plus bracket/comma splitting — grep -qx on the raw dump silently fails."
  - "A conditional spec item ('if Tony says X') can be pre-verified directly — checking mExemptPkgList answered the question without waiting on the board; still raise the request so the card holds in review instead of re-carding forever."
