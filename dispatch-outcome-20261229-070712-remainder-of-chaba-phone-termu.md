# Dispatch outcome — chaba-phone-termux-offload item-4 spec-gap remainder

Card: `chaba-phone-termux-offload-spec-gap-spec-gap` (gen=2; parent
`chaba-phone-termux-offload-spec-gap`, root `chaba-phone-termux-offload`,
ref OPS-3127)
Date: 2026-12-29 · Executor: devin · Host: idc02 · task_class: verify+patch
Attempts 1-3 (tony-omen, executor=claude) died exit=1 in ~3s with zero
commits — executor environment failure, not task logic; this run is the
first real pass.

## What this dispatch did

Audited the real landing state of the 2026-12-23 Board WebView module,
found it never reached chaba-phone main or the device, and delivered a
commit-ready re-implementation on current `origin/main@47a4aad` as a
`git am`-verified patch plus corrected the canonical device-state doc.

Trail: `docs/ssot/jobs/infrastructure/2026-12-29-chaba-phone-termux-offload-item4-board-module.yml`
Patch: `docs/ssot/jobs/infrastructure/2026-12-29-chaba-phone-board-webview-module.patch`

## Findings — why the item is still not live

- `git ls-remote https://github.com/tonezzz/chaba-phone` (this session):
  **no `dispatch/25691223-134914-board-webview` branch on origin** —
  Tony's 2026-12-25 07:37 answer "Pushed it / will push manually" on
  request `chaba-phone-branch-dispatch-25691223-134-8ba45f` did not
  result in a visible branch (never pushed, or pushed-then-deleted;
  tony-dell local may still hold it).
- `origin/main@47a4aad` tree audit: `Modules.kt` has no `"board"`
  module, no `BoardScreen.kt` exists, `git grep board2` hits only
  `BoardApi.kt`/`NeedsYouScreen.kt` (API client paths). The module was
  never merged.
- The phone runs canonical-main builds (vc98 installed 2026-12-25 via
  persona-consolidation merge `7eecd85`; UpdateAgent self-updates) —
  so the installed app has **no kanban surface**. If Termux dies today,
  `/kanban` is gone (phoneapp.py :8000 residuals remain Termux-only by
  design).

## Deliverable — re-implementation patch

Commit `8f0d356` (parent `47a4aad`), exported as format-patch, `git am`
verified onto pristine main:

- `ui/BoardScreen.kt` (new, 115 lines) — WebView ->
  `https://tony-dell.taila0626a.ts.net/apps/board2/` with one-shot LAN
  fallback `http://192.168.2.67/apps/board2/`; mirrors `TradingScreen`'s
  proven WebView-hub pattern exactly (js+domStorage, non-http scheme
  handoff, back-nav, `isForMainFrame` error fallback).
- `modules/Modules.kt` — `ChabaModule("board","Board","kanban
  board",Icons.Filled.ViewKanban,"live")` after the inbox tile.
- `ui/ChabaHome.kt` — `module.id == "board" -> BoardScreen(...)` route.
- `ModulesTest.kt` — `board module is registered as live hub` pin
  mirroring the trading test.

board2 endpoint re-verified live this session (HTTP 200, board HTML);
route `/apps/board2/*` confirmed in `ssot.routes.yml`.

## Housekeeping done

- MDDB `chaba-phone/device-state` updated via `/v1/add` (200): corrected
  the stale "Board module covered natively since 2026-12-23" access-path
  claim, rewrote the phoneapp.py offload-table row (PARTIAL — branch
  absent from origin, patch pending), appended a 2026-12-29 history
  entry with the landing-gap findings + remaining steps.
- Card comms posted (progress + final).

## What remains (operator/Tony-gated — foreign repo, no dispatch push)

1. tony-dell `~/CascadeProjects/chaba-phone`: `git am` the patch onto
   main (or merge the original branch if it still exists locally —
   it carries the 2026-12-23 on-device CDP verify evidence).
2. omen build: `JAVA_HOME=~/tools/jdk-17.0.21.1+2 ./gradlew
   assembleDebug` (git-derived versionCode auto-increments).
3. idc03 `adb install -r` when phone reachable (adb was refusing
   ~04:44 today per sibling dispatch).
4. Termux-dead verify: Board tile renders board2 + a card action POSTs
   200; merge to main stays Tony's call per parent spec.

## Verified this session

- chaba-phone origin refs + main tree (ls-remote, blobless clone in
  `.dispatch-scratch/chaba-phone`, `git show`/`git grep` on `47a4aad`).
- Patch applies: `git am` onto `FETCH_HEAD=47a4aad` rc=0, diff = 4
  files +130.
- board2 live: `curl https://tony-dell.taila0626a.ts.net/apps/board2/`
  -> 200.
- MDDB write confirmed (HTTP 200, new revision).

## Not verified / caveats

- No Kotlin compile — no JDK17/Android SDK on idc02. Code is a
  line-for-line adaptation of `TradingScreen` (compiling on same
  main); only residual risk is `Icons.Filled.ViewKanban` presence in
  material-icons-extended (BOM 2024.12.01 — expected present; fallback
  `Icons.Filled.Dashboard` is a one-line swap).
- Phone on-device state not probed (adb unreachable; out of worktree
  scope) — "no kanban on installed build" rests on main-tree audit +
  the known main-line install lineage.
- `.dispatch-scratch/chaba-phone` is a scratch clone inside the
  worktree (gitignored scratch dir) — it does NOT merge; the patch
  file is the durable artifact.

spec_coverage:
  - item: "4. phoneapp.py kanban UI :8000 -> native screens or WebView"
    status: partial
    note: "WebView board module re-implemented on current chaba-phone main@47a4aad and delivered as git-am-verified patch (docs/ssot/jobs/infrastructure/2026-12-29-chaba-phone-board-webview-module.patch); NOT landed — chaba-phone is a foreign repo outside dispatch push/merge authority, merge+build+install+Termux-dead verify remain operator/Tony-gated; original 2026-12-23 branch confirmed absent from origin"

lessons:
  - "A spec-gap 'partial' can silently become 'lost': the 2026-12-23 board-webview branch was device-verified and Tony answered 'pushed it', yet the branch is absent from origin 4 days later — always re-check `git ls-remote` + the CURRENT main tree before trusting a prior dispatch's delivery claim."
  - "chaba-phone dispatches cannot land code: the repo is foreign to dispatch-repos, git push is guard-blocked, and worktree-confined sessions can't reach tony-dell/omen checkouts — the durable deliverable is a `git format-patch` artifact committed into the chaba repo (precedent: *.patch files under docs/ssot/jobs/) plus an operator request."
  - "`git clone --filter=blob:none` + `git ls-tree`/`git show FETCH_HEAD:` gives full read access to a foreign repo's main tree from inside a worktree — enough to audit 'is feature X on main' without checkout or push rights."
  - "MDDB full-doc read: POST /v1/search returns contentMd untruncated via curl even when the MCP result display truncates; write-back is POST /v1/add {collection,key,lang,contentMd,meta}."
  - "When a card's only uncovered item lives in another repo, spec_coverage 'partial' + a concrete patch artifact + a clickable operator request is the honest close — declaring done would lie about device state."
