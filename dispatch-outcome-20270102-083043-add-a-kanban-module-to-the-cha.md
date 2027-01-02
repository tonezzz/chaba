# dispatch-outcome — chaba-app-kanban-subapp (idc02, attempt after tony-omen exit=1)

## Result: verified no-op — spec already landed on chaba-phone origin/main

The kanban module was implemented and landed upstream on 2027-01-01 by the
antigravity session (commits `11dc5ab` feat(ui) kanban module, `0962f94`
KanbanController+BoardGateway refactor, `5b8d352` done-panel recency +
shared composables + pull-to-refresh, `ba5a9ba` integration test). Tony
answered the publish request the same day: "Landed directly on
chaba-phone origin/main ... Not published (OPS-3754 release ownership)."
The prior spec-gap card `chaba-app-kanban-subapp-spec-gap` (on-device smoke
item) is already `done` via delegation.

This dispatch re-verified the landed state directly rather than trusting
comms (verify-by-surface): ssh tony-dell, `~/CascadeProjects/chaba-phone`,
`git fetch` + inspect `origin/main` @ `ba5a9ba` (tip of main).

### Spec verification on origin/main @ ba5a9ba

- `modules/Modules.kt:47` — `ChabaModule("kanban", "Kanban", "board columns · swipe", Icons.Filled.ViewKanban, "live")` — exact spec.
- `ui/ChabaHome.kt:251` — `module.id == "kanban" -> KanbanScreen(Modifier.padding(pad))`.
- `data/BoardApi.kt` — `cards(column, limit, compact)` → `GET /cards?column=<col>&compact=<c>&comms_tail=0&limit=<n>`; `cardDetail(id)` → `/card/<id>?comms_tail=8` (no compact — code comment documents compact strips requests/ask/action/note); `move(id, column)` → `POST /action {id, do:"move", column, from:"tony"}`; reuses `act`/`respond*`/`verify`/`needsYou`.
- `ui/KanbanScreen.kt` — `HorizontalPager` + `TabRow` (`"$title · $count"` badges), `PullToRefreshBox`, `delay(60_000)` poll, `ModalBottomSheet` detail; Needs-You panel consumes the `/board/needs-you` NyItem feed.
- `ui/KanbanController.kt` — six panels in spec order: Doing, Needs You, Backlog, Review, Lab, Done; Done = `limit=50, compact=1, recentOnly` (fetch cap 1000 + client `updated` desc `take(50)` — bounded, `/cards` has no sort param).
- `ui/board/BoardComponents.kt` — shared composables extracted (NyCard, AnswerControls, action buttons, chips) per spec; consumed by both NeedsYouScreen and KanbanScreen.
- Tests present: `KanbanControllerTest`, `BoardApiTest`, `ModulesTest`, `NeedsYouScreenTest`; prior run verified 140/140 tests + `assembleDebug` green on tony-omen.

### Prior failure explained

The reported failure (`devin-task-20261231-082607` on tony-omen, exit=1 in
4.7s wall) was an infrastructure-level dispatch crash before any work —
not a code problem. By the time this attempt ran, the actual work was
already merged upstream, so no re-implementation was needed (or wanted —
re-doing it would race the landed commits).

### Remaining (not this card's scope)

- On-device smoke happens on the next published APK (OPS-3754 release
  ownership; latest published `chaba-phone-0.9.137-bb472ab.apk` predates
  the kanban commits). Tracked by parent request (answered) + the done
  spec-gap card; no new card needed.

spec_coverage:
  - item: "Modules.kt — ChabaModule(\"kanban\", \"Kanban\", \"board columns · swipe\", ViewKanban, \"live\")"
    status: done
    note: "verified on chaba-phone origin/main @ ba5a9ba, Modules.kt:47"
  - item: "ChabaHome.kt — route module.id == \"kanban\" -> KanbanScreen"
    status: done
    note: "verified ChabaHome.kt:251 on origin/main @ ba5a9ba"
  - item: "BoardApi cards/cardDetail/move + reuse act/respond*/verify/needsYou"
    status: done
    note: "verified BoardApi.kt on origin/main; move posts /action do=move from=tony; cardDetail uses comms_tail=8 without compact (compact strips fields the sheet needs)"
  - item: "KanbanScreen: HorizontalPager + TabRow name+count; Needs You reuses feed + shared composables; compact rows; pull-to-refresh + ~60s poll; inline errors"
    status: done
    note: "verified KanbanScreen.kt + KanbanController.kt + ui/board/BoardComponents.kt on origin/main"
  - item: "Card detail ModalBottomSheet: brief/note/comms_tail/requests+asks/AnswerControls/action row/move-to-column; shared composables extracted"
    status: done
    note: "ModalBottomSheet at KanbanScreen.kt:339; BoardComponents.kt shared file exists"
  - item: "Done panel: recent ~50 only, never fetch unbounded"
    status: done
    note: "done panel limit=50 compact=1 recentOnly; fetch capped at API_LIMIT_CAP=1000 + client updated-desc top-50 (/cards has no sort — verified live by prior dispatch)"
  - item: "All writes via board-api doors only (/action /respond /comment)"
    status: done
    note: "move->/action, answers->/respond*, verify->/comment verified in BoardApi.kt"
  - item: "Verify: assembleDebug or unit-testable compile; manual smoke on device"
    status: done
    note: "done-with-delegation-note: assembleDebug + 140/140 tests green upstream (antigravity, 2026-01-01, commits through ba5a9ba = current main tip); on-device smoke delegated per spec-gap card chaba-app-kanban-subapp-spec-gap (done) — lands with next OPS-3754 published APK"

lessons:
  - "Dispatch cards whose work lives in a DIFFERENT repo (chaba-phone vs chaba worktree) can still be verified remotely: ssh to a host holding the checkout (tony-dell) and inspect origin/main — no local clone needed for a no-op verify."
  - "Before re-implementing a re-dispatched card, read the card's requests[] answers — this card's answered request already recorded the upstream landing commits."
  - "chaba-phone origin remote on tony-dell is 'omen' -> tony-omen:chaba-phone; origin/main == omen/main == ba5a9ba."
