# dispatch-outcome — chaba-app-kanban-subapp (attempt on tony-dell)

## What happened

The kanban module for the Chaba Android app (`~/CascadeProjects/chaba-phone`,
`dev.chaba.phone`) was already implemented by an earlier session on branch
`feat/kanban-module` (v1 `b4346aa` + controller refactor `0666c6d`, pushed to
`origin` on 2026-12-30). This dispatch:

1. Created worktree `~/CascadeProjects/chaba-phone-wt-kanban` and **rebased
   `feat/kanban-module` onto current `main` (`61254b7`)** — clean, no
   conflicts (main's NeedsYouScreen/ChabaHome changes were in different
   regions than the branch's).
2. **Fixed a real spec bug the first pass missed**: `/cards` has NO sort
   param (verified live — `column=done` returns cards.json glob order,
   767 cards unsorted). `limit=50` alone would have shown an arbitrary
   slice, not "recent ~50". Done panel now fetches `compact=1&limit=1000`
   (the API's own cap — bounded, never unbounded) and keeps the 50 newest
   by `updated` desc client-side.
3. **Extracted the shared board composables** (`NyCard`, `AnswerControls`,
   `actionButtons`, `statusChip`, `KindChip`, `WaitBody`, `ActionButtons`,
   `ActionRow`) from `NeedsYouScreen.kt` into
   `ui/board/BoardComponents.kt` per spec (was: same-package visibility
   flips only).
4. **Added `PullToRefreshBox`** around the pager (spec: pull-to-refresh +
   ~60s poll; only the poll + refresh icon existed). `ctrl.refreshing`
   drives the indicator.
5. `BoardApi.cards()` gained a `compact` tier param; `cardDetail` stays on
   `?comms_tail=8` with NO compact — verified in `board-api.py` that any
   compact tier projects away `requests`/`ask`/`action`/`note`, which the
   detail sheet needs (the spec's literal `compact=2&comms_tail=8` would
   have returned a broken sheet).
6. `KanbanControllerTest` 11→12 tests (new: done-panel recency sort/cap);
   fake `BoardGateway` updated for the new signature.

## Result

- Branch: `feat/kanban-module` @ `c6898cc` in `~/CascadeProjects/chaba-phone`
  (worktree `~/CascadeProjects/chaba-phone-wt-kanban`), 3 commits on
  `main@61254b7`. **Local only — push blocked by dispatch-guard; a board
  request asks Tony to `git push --force-with-lease origin feat/kanban-module`
  (rebased, so the 2 stale remote commits `b4346aa`/`0666c6d` are superseded)
  and open a PR.**
- Verify: `compileDebugKotlin` ✅, `assembleDebug` ✅ (APK:
  `app/build/outputs/apk/debug/app-debug.apk`, 33MB),
  `testDebugUnitTest` 115 tests / 1 failure = pre-existing env issue
  (`SpeakerApiLanesTest.unconfigured lanes are skipped` — `ADA_API_KEY*`
  gradle props unset on this host; unrelated to kanban, same failure the
  first session documented).
- Live API checks: `compact=1/2`, `fields=`, `comms_tail`, `limit` cap 1000
  all confirmed against `https://idc03.taila0626a.ts.net:10000`.

## Not done (needs Tony/device)

- On-device smoke (open each panel, answer a request, move a card,
  pull-to-refresh) — no adb device attached to tony-dell; debug APK is
  built and ready (`app-debug.apk`). Install via `adb connect <phone>` +
  `adb install`, or publish through the usual APK path.
- Push + PR — dispatch-guard blocks `git push`; board request filed.

spec_coverage:
  - item: "Modules.kt — ChabaModule(\"kanban\", \"Kanban\", \"board columns · swipe\", ViewKanban, \"live\")"
    status: done
    note: "b917564; ModulesTest updated, passes on rebased main"
  - item: "ChabaHome.kt — route module.id == \"kanban\" -> KanbanScreen"
    status: done
    note: "b917564, survives rebase onto main@61254b7"
  - item: "BoardApi cards/cardDetail/move + reuse act/respond*/verify/needsYou"
    status: done
    note: "cards() gained compact param; cardDetail uses comms_tail=8 WITHOUT compact=2 — verified compact strips requests/ask/action/note the sheet needs (spec's literal URL was broken)"
  - item: "KanbanScreen: HorizontalPager + TabRow name+count; Needs You reuses feed + NyCard/AnswerControls; compact rows ref·title·priority·updated·action_status·brief; pull-to-refresh + 60s poll; inline errors"
    status: done
    note: "c6898cc added PullToRefreshBox; done rows lack brief per compact=1 (spec's own choice for done)"
  - item: "Card detail ModalBottomSheet: brief/note/comms_tail/requests+asks/AnswerControls/action row/move-to-column; shared composables extracted to shared ui/board file"
    status: done
    note: "ui/board/BoardComponents.kt created; NeedsYouScreen + KanbanScreen both consume it"
  - item: "Done panel: recent ~50 only, never fetch unbounded"
    status: done
    note: "deviation: spec said compact=1&limit=50 but /cards cannot sort — implemented compact=1&limit=1000 (API cap, bounded) + client-side updated-desc top-50; limit=50 alone would show arbitrary cards (verified live: 767 done cards unsorted)"
  - item: "All writes via board-api doors only (/action /respond /comment)"
    status: done
    note: "move→POST /action do=move (verified do_move contract); answers→/respond; verify→/comment 'verified'"
  - item: "Verify: assembleDebug or unit-testable compile; manual smoke on device"
    status: partial
    note: "assembleDebug + 12/12 kanban tests green; on-device smoke not possible from tony-dell (no adb device) — APK built, awaiting install/push decision"

## Lessons

- `/cards` has NO sort param — any "recent N of column" spec needs
  over-fetch within `limit<=1000` + client-side sort, or the API needs a
  sort option (backend change, out of scope here).
- `/card/<id>?compact=2` returns ONLY the compact2 field set — it strips
  requests/ask/action/note/comms even with comms_tail. Detail surfaces
  must use `comms_tail=N` alone or an explicit `fields=` list.
- `feat/kanban-module` existed on `origin` with pre-rebase commits —
  updating it needs `--force-with-lease` (rebase rewrote b4346aa/0666c6d
  to b917564/7330afc).
- chaba-phone builds on tony-dell need `JAVA_HOME=/home/tony/tools/jdk17`
  + `ANDROID_HOME=/home/tony/android-sdk` + a `local.properties` with
  `sdk.dir` in each worktree (gitignored, not shared).
