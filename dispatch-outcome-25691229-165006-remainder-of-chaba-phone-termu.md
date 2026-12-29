# Dispatch outcome — chaba-phone-termux-offload item-4 spec-gap remainder (gen=3)

Card: `chaba-phone-termux-offload-spec-gap-spec-gap-spec-gap`
(gen=3; parent `chaba-phone-termux-offload-spec-gap-spec-gap`, root
`chaba-phone-termux-offload`, ref OPS-3127)
Date: 2026-12-29 · Executor: devin · Host: tony-dell (+ ssh to omen)
Uncovered item delivered: `4. phoneapp.py kanban UI :8000 -> native
screens or WebView`

## What this dispatch did — executed the landing, not just re-verified

Prior dispatches (070712 patch artifact, 163315 re-verify on 8d22bc6)
stopped at "patch delivered, operator-gated". This run is on tony-dell —
the only host that can touch the chaba-phone checkout — and Tony's
answered request (`ops-3127-item4-kanban-ui-off-termux-the-11f6eb`,
answered 2026-12-29 07:19: apply patch on tony-dell chaba-phone, build on
omen, install via idc03 adb) authorized exactly this path. Executed:

1. **Branch landed in the real repo.** `~/CascadeProjects/chaba-phone`
   worktree `~/CascadeProjects/chaba-phone-board-wt-20261229`, branch
   `dispatch/20261229-165006-board-webview` off `origin/main@8d22bc6`,
   `git am` of `docs/ssot/jobs/infrastructure/2026-12-29-chaba-phone-
   board-webview-module.patch` → commit `bdd7c5d` (4 files +130:
   BoardScreen.kt WebView→board2, Modules.kt board tile, ChabaHome route,
   ModulesTest pin). Clean apply despite main's diag commits.
2. **Built on omen.** Fetched via `dell` remote → worktree
   `~/chaba-phone-board-wt2` @bdd7c5d →
   `JAVA_HOME=~/jdk-17.0.21.1+2 ANDROID_HOME=~/Android/Sdk ./gradlew
   :app:assembleDebug` → **BUILD SUCCESSFUL in 3m24s**. This retires the
   standing "no Kotlin compile / ViewKanban maybe missing" caveat.
   APK: `omen:~/chaba-phone-board-wt2/app/build/outputs/apk/debug/
   app-debug.apk`, 55.4 MB, sha256
   `edaf589423a5c60d4c16b5c0b0d48745b190543a4b7bcb17d803fdee3f931563`,
   vc119 / 0.9.119+bdd7c5db (> installed vc118, adb-install-safe).
3. **MDDB device-state updated** (`chaba-phone/device-state`, rev after
   f7dca7b3): phoneapp offload row now records branch+commit+APK+remaining
   steps; history entry appended.
4. **Board request raised** on this card: merge-to-main + publish-apk
   (recommended — phone self-updates, no adb needed) vs adb-install vs
   leave. Request id `ops-3127-item4-board-module-is-now-lande-ee38b9`.

## Why install did not happen

Phone is off-net this session (probed ~17:05 ICT): watchdog reports
`tailnet_up=no`, ssh fail ~13.7h, app heartbeat stale ~20min; adb
`100.92.65.6:5555` timeout and `192.168.2.78:5555` refused from BOTH
tony-dell and omen (same /24); `adb mdns services` empty; phoneapp
`:8000` refused. Nothing to install to. The two finish paths are now
one-word decisions for Tony (see request) or automatic once the phone
wakes and he merges.

## Verified this session

- `git ls-remote` + blobless clone: chaba-phone `origin/main@8d22bc6`
  still has NO board module; phone heartbeats vc118=8d22bc6 → device has
  no kanban surface today.
- `git am` on real checkout: rc=0 → `bdd7c5d`; `git show --stat` = the
  same 4-file +130 diff as the patch artifact.
- omen `assembleDebug` on `bdd7c5d`: BUILD SUCCESSFUL (only pre-existing
  deprecation warnings).
- Update channel version.json = vc118/8d22bc6 = phone — nothing
  board-related published.
- MDDB write confirmed (doc returned, meta updated_by=this dispatch).

## Not verified / caveats

- No on-device render/action — phone unreachable; BoardScreen mirrors
  TradingScreen's proven WebView-hub pattern and compiles clean.
- Original device-verified commit `3e254d0`
  (`dispatch/25691223-134914-board-webview`) still exists locally on
  tony-dell + omen worktree `~/chaba-phone-verify-board` — Tony picked
  the patch path; if he prefers the CDP-verified original, it can be
  rebased instead (same design, older simpler BoardScreen).
- Sibling dispatch `20261229-163315` (gen-2 card, idc02) re-verified the
  same item at 16:40 and updated MDDB; this run is the one that executed
  the landing — no code race (163315 is verify-only, cannot reach
  tony-dell/omen checkouts).
- Did NOT push chaba-phone branch to origin, did NOT commit to main, did
  NOT publish to the update channel — all remain Tony's call per spec.

Trail: `docs/ssot/jobs/infrastructure/2026-12-29-chaba-phone-termux-
offload-item4-board-module-landing.yml`

spec_coverage:
  - item: "4. phoneapp.py kanban UI :8000 -> native screens or WebView"
    status: partial
    note: "WebView board module now a real branch dispatch/20261229-165006-board-webview@bdd7c5d off origin/main@8d22bc6 (tony-dell ~/CascadeProjects/chaba-phone-board-wt-20261229; omen dell/dispatch/... + ~/chaba-phone-board-wt2) AND compiled vc119 APK on omen (BUILD SUCCESSFUL, sha256 edaf5894...) — but NOT on chaba-phone main (merge is Tony's call) and NOT on device (phone off-net; install needs merge+publish-apk or adb when reachable). Remaining steps are one-word operator decisions — board request ops-3127-item4-board-module-is-now-lande-ee38b9 raised."

lessons:
  - "Spec-gap remainder cards CAN be executed for real when the dispatch lands on the right host: this card routed to tony-dell (the chaba-phone checkout host) — ssh to omen for the build worked fine; the 'foreign repo' wall only applies to push/merge authority, not local branch+compile."
  - "chaba-phone release path without merge: branch -> omen fetch via `dell` remote -> worktree -> assembleDebug -> APK artifact; publish-apk.sh is main-guarded so channel publish legitimately waits for Tony's merge."
  - "Phone install verification needs the phone on-net: tailnet down + LAN adb refused + mDNS empty + phoneapp :8000 dead = genuinely unreachable, not a path problem — probe all three transports before declaring install blocked."
  - "MDDB REST write: POST http://100.102.134.91:11023/v1/add {collection,key,lang,contentMd,meta}; :11027 is the cms-only plane (device-state not there), :9000 is MCP-only."
