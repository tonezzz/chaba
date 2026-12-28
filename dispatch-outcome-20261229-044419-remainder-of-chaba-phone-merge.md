# Dispatch outcome — REMAINDER of chaba-phone-merge-fix-app-update-surviva-670a00 (spec-gap)

Card: `chaba-phone-merge-fix-app-update-surviva-670a00-spec-gap` (OPS-3252)
Dispatch: `20261229-044419-remainder-of-chaba-phone-merge` on mn01
Trail: `docs/ssot/jobs/infrastructure/2026-12-25-chaba-phone-updfix-merge-main.yml` (`rerun_20261229_044419:`)

## Result: no-op — all three uncovered spec items were already satisfied

This spec-gap card was auto-filed because dispatch `20261225-002827`
declared three items not-done/partial. A later dispatch on the parent
(`20261225-140319`, 2026-12-25 ~14:20) found the landing had already
happened via the persona-consolidation merge and executed the full
device DONE-WHEN. This session re-verified live state rather than
trusting the trail:

- **Push per repo convention — done (nothing left to push).**
  `git fetch` on tony-dell `~/CascadeProjects/chaba-phone` shows
  `origin/main` tip = `47a4aad` (advanced well past `9a1e2cb` since
  2026-12-25). `git merge-base --is-ancestor` confirms both `edc29a3`
  (survival-fix tip: keepalive + specialUse) and `7eecd85`
  (persona-consolidation merge carrying it) are ancestors of
  `origin/main`. The fix reached canonical main on 2026-12-25 11:08 via
  `dispatch/20261225-persona-consolidation`; no dispatch session ever
  needed push authority in the end.

- **DONE-WHEN: fix commits on canonical branch — done.** Content
  re-verified on the CURRENT tip `47a4aad` (not just the 12-25 tip):
  `agent/KeepAliveWorker.kt` present; `AndroidManifest.xml` carries
  `FOREGROUND_SERVICE_SPECIAL_USE`, `foregroundServiceType=
  "microphone|camera|location|specialUse"`,
  `PROPERTY_SPECIAL_USE_FGS_SUBTYPE="chaba_device_agent"`,
  `KeepAliveInitializer` meta-data; `ChabaService.kt` API34+ candidates
  = `fgTypeMask(), MICROPHONE, SPECIAL_USE`. The fix survived four days
  of main-line churn.

- **DONE-WHEN: debug APK installs cleanly, isForeground
  types=0x40000000 after update — done (evidence 2026-12-25).**
  Dispatch 140319 built `origin/main@9a1e2cb` (vc98/0.9.98) on tony-omen,
  `adb install -r` x2 on the locked Honor (Success), post-update dumpsys
  `isForeground=true types=0x40000000`, logcat showed the textbook
  fallback `mask=0xc8 FAIL -> mask=0x80 FAIL -> specialUse ->
  0x40000000`. Parent card is `column: done`, archived 2026-12-26.
  Phone is adb-unreachable again this session (idc03:
  100.92.65.6:37691/:5555 + 192.168.2.78:5555 all refused) — no fresh
  dumpsys taken, but the literal done-when was already demonstrated on
  a canonical-main build and the fix content persists on tip.

## Housekeeping done

- Trail doc updated: `status:` now reads LANDED; new
  `rerun_20261229_044419:` section with the re-verification evidence.
- Stamped `spec_verified: 2026-12-29` on the spec-gap card via
  /card-set (infra refs in spec all re-checked live).
- Posted progress + final comms on the card; `no-op` marker posted.

## How to verify

```
ssh tony-dell 'cd ~/CascadeProjects/chaba-phone && git fetch origin -q && \
  git merge-base --is-ancestor edc29a3 origin/main && echo fix-on-main && \
  git show origin/main:app/src/main/AndroidManifest.xml | grep -i specialuse && \
  git ls-tree origin/main --name-only -r | grep KeepAliveWorker'
# expect: fix-on-main + SPECIAL_USE manifest lines + KeepAliveWorker.kt
# device evidence: dispatch-outcome-20261225-140319-*.md + trail doc rerun_20261225_140319
```

spec_coverage:
  - item: "push per repo convention"
    status: done
    note: "Nothing to push — fix content reached origin/main via persona-consolidation merge 7eecd85 (landed 2026-12-25); edc29a3+7eecd85 confirmed ancestors of current tip 47a4aad"
  - item: "DONE-WHEN: fix commits present on the canonical branch"
    status: done
    note: "origin/main@47a4aad carries KeepAliveWorker.kt + SPECIAL_USE manifest + specialUse service candidates (content-equivalent to 0aec802+77bd33f via edc29a3/7078af4); verified live this session"
  - item: "DONE-WHEN: debug APK installs cleanly, isForeground types=0x40000000 after update"
    status: done
    note: "Proven 2026-12-25 by dispatch 140319: vc98 APK from origin/main, install -r x2 Success on locked Honor, dumpsys isForeground=true types=0x40000000 (evidence in trail doc + outcome doc); phone unreachable now but done-when already demonstrated"

lessons:
  - "Spec-gap remainder cards can be fully satisfied by later sibling dispatches on the parent — ALWAYS re-check git ancestry + prior outcome docs before redoing work; this card's 3 items were all closed by dispatch 20261225-140319 four days ago."
  - "board-api /card-set requires a `reason` field for audited routing edits — 'reason required — routing edits are audited' otherwise."
  - "adb connect to the Honor phone hangs (not just refuses) when unreachable — wrap in `timeout` or the ssh call stalls the session."
  - "origin/main on chaba-phone moves fast (vc98 -> ~vc100+ in 4 days); verify fix presence on the CURRENT tip, not the tip at the time of the original dispatch."
