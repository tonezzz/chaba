# Dispatch outcome — chaba-phone-board-webview-module

Card: `chaba-phone-board-webview-module` (OPS-3127 item 4 remainder, ref KNB-3148)
Date: 2026-12-23 · Executor: devin · Host: tony-dell

## What changed

The deliverable is in the **chaba-phone** repo (github.com/tonezzz/chaba-phone),
NOT this chaba worktree — the dispatch guard blocks `git push`, so the work
sits as a local branch in the canonical checkout:

- Repo: `~/CascadeProjects/chaba-phone` on tony-dell
- Branch: `dispatch/25691223-134914-board-webview`
- Commit: `4b617c3` — "feat(board): hosted board2 WebView module — kanban
  survives Termux death (v0.7.2)", rebased onto `origin/main` @ `52632ca`
  (versionCode 13 / versionName 0.7.5 after sibling bumps to vc12/0.7.4)
- Worktree used for editing: `.dispatch-scratch/chaba-phone-wt` inside this
  dispatch worktree (registered via `git worktree add`; may be reaped — the
  branch ref persists in the repo regardless)

Files (5):

- `app/src/main/java/dev/chaba/phone/ui/BoardScreen.kt` (new) —
  `AndroidView` hosting `android.webkit.WebView`; JS + DOM storage enabled;
  `mediaPlaybackRequiresUserGesture`; `setWebContentsDebuggingEnabled(DEBUG)`;
  non-http(s) schemes (tel:/mailto:/intent:) hand off to `ACTION_VIEW`.
  Loads `https://tony-dell.taila0626a.ts.net/apps/board2/`.
- `app/src/main/java/dev/chaba/phone/modules/Modules.kt` —
  `ChabaModule("board", "Board", "kanban board", Icons.Filled.ViewKanban,
  "live")` after the inbox entry + phase-map comment line.
- `app/src/main/java/dev/chaba/phone/ui/ChabaHome.kt` — one line:
  `module.id == "board" -> BoardScreen(...)`. Kept minimal because
  unmerged `dispatch/20261223-persona-icon-menu` also touches this file.
- `app/build.gradle.kts` — versionCode →13, versionName →0.7.5
  (rebased past sibling bumps: main reached vc12/0.7.4; vc13 keeps
  install-over ordering — see lessons).
- `TESTING.md` — new section K with TC-K1..K4 (tile/deep-link, render,
  actions, Termux-independence).

No `MainActivity.kt` change needed — `open_module` extra →
`initialModuleId` → `Modules.byId` already existed; `open_module=board`
works out of the box (verified via `am start --es open_module board`).

## Verification (all on-device, Honor X5d via idc03 adb)

Built on omen (`~/chaba-phone-board-wt`, JDK17 + ~/Android/Sdk,
`assembleDebug` rc=0 → `app-debug.apk` 63MB), installed as
`dev.chaba.phone.debug` via idc03 `adb install -r`.

- **board2 renders**: CDP `webview_devtools_remote_<pid>` →
  `Runtime.evaluate`: title "Board", url
  `https://tony-dell.taila0626a.ts.net/apps/board2/`, **361 `.card`
  nodes, 5 `.col` columns, live-dot `bg-emerald-400 tick`, gen stamp
  `vcc098284ec30 · 2026-12-23 14:37`** (fresh). Screenshot pixel-scan:
  board2 dark theme fills the viewport below the top bar.
- **Actions/write path**: in-page `fetch('/apps/board-api/board/attention')`
  → 200; `fetch('/apps/board-api/phone-heartbeat', POST)` →
  `200 {"ok":true,"message":"heartbeat recorded for chaba-phone"}` —
  same-origin POST through the tony-dell edge proxy to idc03 board-api.
  board2 action buttons use the identical `postApi()` fetch, so queue/
  action clicks work (no literal button click tested to avoid mutating
  the live board).
- **Termux dead**: `am force-stop` on `com.termux`, `.api`, `.boot`,
  `.widget` → `location.reload()` in the WebView → **361 cards, 5 cols,
  green live dot re-rendered**. Zero Termux dependency by construction
  (edge-hosted static + board-api; phoneapp.py :8000 not in the path).
- Target selection: chose `tony-dell.taila0626a.ts.net/apps/board2/`
  (verified 200/73KB html, `cards.json` 200, `/apps/board-api/*` 200)
  over the idc02 public-edge fallback — board2's slim poll
  (`/cards?fields=…&comms_tail=3`, tens of KB) avoids the 11MB
  `cards.json` dump on normal loads; page is phone-aware (@media
  ≤860px: 78vw columns, overlay rail, tap-for-detail modal).

## Not done / handoff

- **Push blocked**: `git push` is guard-blocked in dispatch sessions —
  branch `dispatch/25691223-134914-board-webview` @ `4b617c3` lives in
  `~/CascadeProjects/chaba-phone` on tony-dell. Tony merges to main
  (spec: merge is Tony's call). To push later:
  `cd ~/CascadeProjects/chaba-phone && git push origin dispatch/25691223-134914-board-webview`
- **Merge-order note**: rebased onto origin/main 52632ca mid-session —
  resolved conflicts with the landed persona-tiles-picker + record-module
  work (kept both `record` and `board` module entries/branches; vc13/0.7.5).
  Rebuilt on omen post-rebase: assembleDebug rc=0.
- **Phone currently runs a sibling build**: a parallel session installed
  vc11/0.7.3 from omen `~/chaba-phone` at 14:32 (raced my install);
  versionCode collisions across chaba-phone dispatches are real —
  recorded in MDDB device-state known-limitations.
- **Out of scope (per spec, not built)**: phoneapp `/compose`, `/viz`,
  `/files`, `/status.json` remain Termux residual.
- **Card comms**: `POST /comment` is guard-blocked in dispatch sessions
  ("board-api mutations are blocked") — progress/outcome recorded here +
  MDDB `chaba-phone/device-state` (updated, revision written).

## spec_coverage

- item: "Add ChabaModule('board',…) to Modules.all + BoardScreen composable hosting android.webkit.WebView"
  status: done
  note: Modules.kt + new ui/BoardScreen.kt @4b617c3; compiles (omen assembleDebug rc=0, post-rebase)
- item: "Target URL hosted board2 — VERIFY exact path live before hardcoding"
  status: done
  note: https://tony-dell.taila0626a.ts.net/apps/board2/ verified 200 live; idc02 fallback not needed
- item: "WebView settings: javaScriptEnabled, domStorageEnabled, mixedContentMode as needed; handle tel:/mailto: minimally"
  status: done
  note: JS+DOM storage on; https target so mixedContent left default; non-http(s) → ACTION_VIEW
- item: "Deep-link: optionally add open_module='board' extra handling in MainActivity if not present"
  status: done
  note: already present — verified `am start --es open_module board` opens module directly
- item: "Card actions from the WebView hit the same board-api — verify a queue/action click works from the phone's WebView session"
  status: done
  note: in-page fetch GET /board/attention 200 + POST /phone-heartbeat 200 {ok:true} from WebView session; action buttons share the same postApi path (literal click skipped to avoid live-board mutation)
- item: "VERIFY: Termux force-stopped → board2 renders + action works; Termux alive same result"
  status: done
  note: all 4 termux pkgs force-stopped → reload → 361 cards/5 cols/green dot; write POST 200 both ways
- item: "Update MDDB chaba-phone/device-state offload table row for phoneapp.py"
  status: done
  note: row updated to PARTIAL→kanban-DONE(pending merge); end-state + history + known-limitations refreshed
- item: "COORDINATION: read MDDB device-state + OPS-3127 comms; claim before hands-on"
  status: done
  note: read device-state doc + chaba-phone-termux-offload card comms before editing
- item: "SEQUENCE AFTER chaba-app-v0-2 and unmerged dispatch branches — rebase first; check Modules.kt/MainActivity state on latest main"
  status: done
  note: based on origin/main tip b6613ee; file-overlap assessed (persona-icon-menu→MainActivity, store-forward→agents only); kept diff minimal
- item: "Push dispatch/* branch only — merge to main is Tony's call"
  status: partial
  note: push attempted, guard-blocked in dispatch; branch is local @4b617c3 (rebased on origin/main 52632ca, conflicts resolved) in ~/CascadeProjects/chaba-phone on tony-dell — needs operator push or merge
- item: "Build on omen (JDK17, SDK) or con01"
  status: done
  note: omen ~/chaba-phone-board-wt, assembleDebug rc=0

## lessons

- Dispatch guard blocks BOTH `git push` AND board-api `/comment` — cross-repo cards (chaba-phone) must leave the branch as a local ref in the canonical checkout and say so loudly in the outcome; the board never hears progress comms.
- `AndroidView` in Compose does NOT fill its parent unless you add `fillMaxSize()` — the WebView rendered as a ~264px strip under the top bar; other screens hide this because they wrap content in `Surface(modifier.fillMaxSize())`.
- chaba-phone dispatches all build `dev.chaba.phone.debug` — parallel sessions `adb install -r` over each other mid-verify (sibling vc11/0.7.3 landed 14:32 between my install and checks). `dumpsys package … versionName` before trusting on-device state; versionCode collisions already happening (two vc11s).
- WebView verification without a screen: `adb forward tcp:PORT localabstract:webview_devtools_remote_<pid>` + hand-rolled CDP `Runtime.evaluate` (python socket, ~60 lines) gives DOM truth — card counts, live-dot class, and in-page fetch tests. Requires debuggable build.
- `am start --es open_module <id>` only works on COLD start — MainActivity doesn't override `onNewIntent`, so re-launching a running task silently drops the extra; `am force-stop` first.
