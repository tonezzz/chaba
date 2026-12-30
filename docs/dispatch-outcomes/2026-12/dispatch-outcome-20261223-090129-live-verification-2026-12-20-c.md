# Dispatch outcome — chaba-phone-find-a-non-foreground-keepal-8426bb (attempt 2)

## What changed

Committed `docs/ssot/jobs/infrastructure/2026-12-23-phone-nonforeground-keepalive-decision.yml`
— the decision record the OPS-3120 follow-up card (`chaba-phone-adb-tcpip-persistence`)
already referenced but which attempt 1 never landed (zero-commit failure).

## Result — done-when (a) satisfied in production

The card asked to find a non-foreground keepalive after v3.3's `am unfreeze
--sticky` was disproven on MagicOS 9. The answer already exists and is deployed:

- **v3.9/v3.10 `routine_thaw=widget-helper`** — a Termux:Widget NoDisplay shortcut
  (`com.termux.widget/.TermuxLaunchShortcutActivity`, Theme.NoDisplay + noHistory)
  runs a no-op `~/.shortcuts/tasks/watchdog-thaw` via TermuxService APP_SHELL,
  `background=true`. Pure service poke, zero focus steal. Verified live in the
  OPS-2919 controlled experiment (34/34 pokes under keyguard, never visible,
  node healthy) and in the 2026-12-21 natural-lock verification (48/48 clean).
- **Fallback chain intact**: widget helper → v3.8 FileReceiver+launcher-reset →
  TermuxActivity FG only after sustained ssh failure (FG_AFTER=120s).
- **Path 1 (app-launch-manual UI) disproven**: toggles populate
  `mNeverOptimizeApps` but never `CachedFreezerManager.mExemptPkgList` — the UI
  setting and the freezer store are disconnected; adb can't write it.
- **Path 2 (exported components) exhausted**: RunCommandService + both
  ContentProviders are `com.termux.permission.RUN_COMMAND`-walled; no exported
  receivers; `cmd powergenius` has no shell surface; com.termux.api is a
  separate cgroup.
- **Path 3 (alternate topology)**: documented as deferred to the native-app /
  OPS-3120 track — a second-uid listener is product work, not a watchdog patch.
- **Residual risk named**: the 2026-12-22 outage showed the weak link is now
  adb *transport* reachability (adb :5555 doesn't survive reboot), not the thaw
  mechanism — tracked by OPS-3120.

## How to verify

- `git show ecfbc498ace` — the decision record.
- Cross-check evidence: `docs/ssot/jobs/infrastructure/2026-12-21-phone-widget-thaw-experiment.yml`,
  `2026-12-21-phone-watchdog-v39-widget-deploy.yml`,
  `2026-12-20-phone-watchdog-nonui-thaw-candidates.yml`,
  `scripts/host/idc03/phone-watchdog.sh` (ROUTINE_THAW/WIDGET_THAW block ~L367-384).
- Live: `tail ~/.local/state/phone-watchdog.log` on idc03 for
  `routine_thaw=widget-helper`; status JSON at
  `~/.local/state/phone-watchdog-status.json`.

spec_coverage:
  - item: "Path 1 — verify on-device whether Honor 'App launch → Manage manually' prevents PowerGenius CachedFreezer"
    status: done
    note: "Disproven at mechanism level — toggles never populate mExemptPkgList (dumpsys evidence, honor-app-launch-exemption card + nonui-thaw-candidates record); 30-min immunity test moot since no freezer-side exemption exists to engage."
  - item: "Path 2 — enumerate com.termux exported components for a non-UI poke target"
    status: done
    note: "2026-12-20-phone-watchdog-nonui-thaw-candidates.yml: all adb-reachable surfaces permission-walled; the working non-UI surface found is the Termux:Widget shortcut chain, wired as v3.9 routine_thaw."
  - item: "Path 3 — investigate alternative keepalive topologies off the com.termux cgroup"
    status: done
    note: "Documented in decision record: second-uid listener deferred to native-app/OPS-3120 track; not required for done-when."
  - item: "Path 4 — if none work, accept/tune v3.2 foreground-poke loop"
    status: done
    note: "Condition not triggered — invisible widget path exists; FG remains only as post-120s-ssh-fail escalation."
  - item: "Done when: (a) verified non-UI thaw wired into phone-watchdog, or (b) app-launch-manual verified, or (c) documented acceptance of v3.2 trade-off"
    status: done
    note: "(a) satisfied: widget-helper routine_thaw deployed v3.9+ and live-verified (OPS-2919 34/34 invisible pokes; natural-lock 48/48)."

lessons:
  - "Zero-commit dispatch retry: attempt 1 did all the investigation and filed OPS-3120 but died before committing the decision doc — always commit the record early, then refine."
  - "The referenced-but-uncommitted-doc pattern: follow-up cards cite decision docs by path; if the doc never lands, the citation dangles — grep card specs for docs/ssot/jobs paths before assuming prior work exists."
  - "adb :5555 does not survive reboot on MagicOS (persist.adb.tcp.port unsettable); after any phone reboot expect ep=none until OPS-3120 lands — ssh :8022 may still be open."
  - "Honor 'Manage manually' app-launch toggles are a dead end for CachedFreezer — they populate mNeverOptimizeApps only; do not re-test them as a freeze fix."
