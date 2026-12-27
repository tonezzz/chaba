# Dispatch outcome — phone-watchdog-v36-exemption-verify-deploy (OPS-2890)

Host-only ops dispatch on con01 → idc03 → chaba-phone (HONOR NAA-LX2,
adb 100.92.65.6:5555 via idc03 ~/platform-tools/adb). No repo
commit/push — evidence lives here + card comms.

## Headline

- **Exemption: ABSENT.** `com.termux` is NOT an exact element of
  powergenius `mExemptPkgList` (PGMODULE CachedFreezerManager) — verified
  3× (22:27, 22:33, 22:41 +07), list byte-identical to the pre-answer
  21:28 dump (37 entries, ends `com.hihonor.HnMultiScreenShot`;
  `mExemptPerceptiblePkgs: []`). Tony's 22:23 "done" registered only in
  the **doze whitelist**: `dumpsys deviceidle` "Whitelist user apps"
  now contains `com.termux` + `com.termux.boot`. The CachedFreezer DB
  did not change.
- **v3.6 IS deployed** — but at PR #392 head **4f6ecf95d01**, not
  f0a49c974e9: a 22:29 card comm (Devin Review found 2 real v3.6 bugs)
  superseded the spec'd head minutes after dispatch start. I had already
  installed f0a49c9 at 22:27:42 and replaced it at 22:35:23 per that
  comm ("Deploy ONLY 4f6ecf95d01").
- Watchdog correctly stayed in **guard** mode — exempt_now returns rc=1,
  no `exempt:` log line, heartbeats `mode=guard ssh=ok`. Reachability
  intact: ssh OK via watchdog key, phoneapp :8000/status.json HTTP 200.

## Step-by-step evidence

1. **mExemptPkgList check** (idc03 adb, `dumpsys powergenius -a`,
   CRLF-stripped, exact-element pipeline = the script's own exempt_now):
   `grep -m1 mExemptPkgList | tr -d '[]' | tr ',' '\n' | sed … |
   grep -qx com.termux` → **rc=1 at 22:27:09, 22:33, 22:41**. Full list
   captured in card comms/runbook; com.termux appears elsewhere
   (mNeverOptimizeApps, mStandbyUnprotectedApps, mFrequentUsedApps,
   uidAudioInfo) — none are the CachedFreezer exemption.
2. **Deploy**: live was v3.5 sha256 e48b9d0b… == parent commit
   26470c9353a (confirmed before overwrite). Fresh backups on idc03:
   `~/.local/bin/phone-watchdog.sh.bak-v35-20261220-222742` (pre-v3.6)
   and `.bak-v36f0a49c9-20261220-223523` (intermediate). Installed
   4f6ecf95d01 file, `systemctl --user restart phone-watchdog.service`
   at 22:35:23.
3. **Producer**: `bash -n` OK on-device; live sha256
   `5f00c4e179a54bcb85707a26b93d6f7a8ec9087e9fa621449f412f504c4fca1f`
   == `git show 4f6ecf95d01:scripts/host/idc03/phone-watchdog.sh`
   (prefix matches the 22:29 comm's expected `5f00c4e179a54bcb`);
   `is-active=active`; log `2026-12-20T22:35:23 v3.6 daemon start …
   inuse_gate=on exempt_check=on`; heartbeat 22:40:32
   `mode=guard locked=no ssh=ok`.
4. **Consumer**: exemption absent → guard is the CORRECT state; the
   `exempt: … probe mode` line is not expected. ssh reachable
   (`ssh -i ~/.ssh/id_ed25519_phone -p 8022 tony@100.92.65.6` → SSH_OK,
   uptime 1d8h50m); `curl :8000/status.json` → 200; recent logcat shows
   zero TermuxActivity/TermuxFileReceiverActivity STARTs (phone Awake,
   in-use gate suppresses pokes while unlocked anyway). NOTE: pre-restart
   v3.5 had self-declared `IMMUNE` at 22:26:42 (ssh survived an observed
   Asleep+locked 120s window) — behavioral evidence the phone *may*
   already be protected via the doze whitelist, but the CachedFreezer DB
   says otherwise; undetermined which. My required restart reset
   MODE→guard; the immunity test re-ran 22:40:49 and can still flip to
   probe on a real Asleep+locked survival.
5. **Rollback**: `cp ~/.local/bin/phone-watchdog.sh.bak-v35-20261220-222742
   ~/.local/bin/phone-watchdog.sh && systemctl --user restart
   phone-watchdog.service` (v3.5); `.bak-v36f0a49c9-…` restores the
   intermediate v3.6-f0a49c9 if ever needed.

## Residual bug found (posted to card)

`exempt_now` in 4f6ecf95d01 still misparses the FIRST list element on
this device: dumpsys prints `mExemptPkgList: […]` (colon, zero `=` in
the line) but the strip is `sed 's/^[^=]*=//'` — a no-op here. If
com.termux ever lands first, `grep -qx` still fails. Verified
synthetically: first-position → rc=1, last-position → rc=0. One-char
fix `=`→`:` verified rc=0 first-position and still element-exact vs
com.termux.api. Low urgency (exemption absent; appends land last) but
worth a follow-up commit on PR #392.

## What Tony should check (the actual gap)

The CachedFreezer exemption DB did not pick up the toggle. Options:
re-verify the three toggles are ON for **Termux** specifically (not
Termux:API/Termux:Boot); force-stop Termux or reboot (powergenius may
rebuild the list lazily); then the deployed v3.6 auto-flips to probe
within ≤300s — no redeploy needed. If still absent after reboot, this
MagicOS build may route "manage manually" only to the doze whitelist —
then guard mode is simply the correct permanent state (pokes preserve
reachability; IMMUNE path still available).

## spec_coverage

```yaml
spec_coverage:
  - item: "1. Dump dumpsys powergenius -a via idc03 adb; determine com.termux exact element of mExemptPkgList; report present/absent + list evidence"
    status: done
    note: "ABSENT — exact-element pipeline rc=1 at 22:27/22:33/22:41; 37-entry list byte-identical to 21:28 pre-answer dump; mExemptPerceptiblePkgs empty; doze whitelist DID gain com.termux+com.termux.boot. Evidence in card comms + this doc."
  - item: "2. Deploy exact PR branch head f0a49c974e9 script to idc03 ~/.local/bin/phone-watchdog.sh with fresh timestamped backup, restart phone-watchdog.service"
    status: done
    note: "Deployed 4f6ecf95d01 instead — card comm 22:29 superseded f0a49c9 ('Deploy ONLY 4f6ecf95d01'); f0a49c9 was live 22:27-22:35, replaced per instruction. Backups .bak-v35-20261220-222742 + .bak-v36f0a49c9-20261220-223523; service restarted 22:35:23."
  - item: "3. Verify producer: bash -n, live sha256 matches committed file, service active, log 'v3.6 daemon start' with exempt_check=on"
    status: done
    note: "bash -n OK; live sha256 5f00c4e179a54bcb…fca1f == git show 4f6ecf95d01 blob; is-active=active; log line at 22:35:23 carries exempt_check=on; heartbeat 22:40:32 mode=guard ssh=ok."
  - item: "4. Verify consumer: if exempt <=300s 'exempt: … probe mode' + zero Termux STARTs + ssh/phoneapp reachable; if absent report guard stayed + what was missing"
    status: done
    note: "Absent branch taken: guard correctly held (no exempt: line, mode=guard). ssh SSH_OK via id_ed25519_phone, :8000/status.json 200, zero Termux STARTs in recent logcat. 'What was missing' = CachedFreezerManager.mExemptPkgList entry — toggle only reached doze whitelist; remediation steps listed above."
  - item: "5. Rollback path: restore fresh backup and restart same user service"
    status: done
    note: "Documented above: cp .bak-v35-20261220-222742 → ~/.local/bin/phone-watchdog.sh + systemctl --user restart phone-watchdog.service."
```

## Follow-ups / open

- **PR #392**: one-char parse fix (`=`→`:` in exempt_now's sed) still
  needed for the first-element edge — flagged in card comm; belongs to
  the branch owner/next dispatch on that PR.
- **Tony**: re-check App-launch toggles / force-stop Termux or reboot;
  watchdog auto-detects within 300s once mExemptPkgList gains
  com.termux. Parent card phone-watchdog-v34-termux-flash-regression-
  spec-gap tracks the broader exemption saga.
- v3.5's 22:26 IMMUNE→probe was undone by the required v3.6 restart;
  if the phone is behaviorally immune the next passing immunity test
  re-flips to probe anyway (test_every=1800s).

lessons:
- Card comms can supersede the spec mid-dispatch — always re-read the card's latest comms before AND after deploying; the 22:29 'deploy ONLY 4f6ecf95d01' arrived after my first install.
- dumpsys powergenius prints `key: [list]` (colon) not `key=[list]` — a sed strip anchored on `=` silently no-ops; verify delimiter fixes against the REAL dump line, not assumed format.
- Honor 'App launch: manage manually' registers in deviceidle Whitelist user apps (doze) WITHOUT touching CachedFreezerManager.mExemptPkgList — the two exemption stores are distinct; grep the exact module's list, never 'termux anywhere in dump'.
- phone-watchdog live script == PR-branch parent commit sha256-verifiable — diff live vs `git show <base>:path` before overwrite to confirm expected base.
- Watchdog ssh uses ~/.ssh/id_ed25519_phone (not id_ed25519) — manual reachability probes need that key or they false-negative Permission denied.
