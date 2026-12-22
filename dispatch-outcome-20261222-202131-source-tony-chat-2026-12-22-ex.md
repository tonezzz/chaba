# Dispatch outcome — needs-you-standalone-surface (OPS-3063)

Date: 2026-12-22 ~20:45 +07. Runner: tony-omen. Branch: dispatch/20261222-202131-source-tony-chat-2026-12-22-ex.

## What I found on arrival

Items 1+2 were already DONE by an earlier inline session (card comms ~20:02–20:25):
`stacks/web/public/apps/needs-you/index.html` live on both edges, phoneapp
`/needs-you` iframe route live, and `GET /board/needs-you` live on board-api.

**Fragility found:** that work was sitting UNCOMMITTED in the idc03 served
checkout (`M scripts/board/board-api.py`, `M scripts/board/board_views.py`,
`?? stacks/web/public/apps/needs-you/`). I pulled the exact diff + page into
this worktree and committed it (49c9c320e5c) so the merge lands it durably.
If kanban-commit sweeps the identical content first, the merge is a no-op.

## What I did

1. **Canonical web surface (item 1)** — verified live: idc02 tailnet
   `https://idc02.taila0626a.ts.net/apps/needs-you/` → 200/20498B;
   `tony-dell.taila0626a.ts.net/apps/needs-you/` → 200/20498B;
   `/apps/board-api/board/needs-you` proxied 200 via dell :8080.
   `tony-ha.surf-thailand.com` 302s to Cloudflare Access login — expected
   edge auth, not a page fault. Ported `bv.needs_you()` smoke test returns
   all 6 kinds (request, ask, wait, stale-review, stale-claim, failed).

2. **PWA iframe eval (item 2)** — re-verified live: `http://100.92.65.6:8000/needs-you`
   → 200, iframe src `https://tony-dell.taila0626a.ts.net/apps/needs-you/`;
   `/kanban` links `/needs-you`. Iframe UX eval verdict: works; the native
   module (item 3) is the better surface going forward.

3. **Android native module (item 3)** — chaba-phone repo
   (`~/chaba-phone` on omen = build mirror of `~/CascadeProjects/chaba-phone`
   on tony-dell → github.com/tonezzz/chaba-phone):
   - `data/BoardApi.kt`: added `needsYou()` parsing all 6 kinds from
     `/board/needs-you` (single source of truth — no nyItems port to Kotlin),
     plus `respondRequestOption/Text`, `respondAskOption/Text`, `act()`
     (queue/hold/retry/close), `verify()` (/comment 'verified').
   - `ui/NeedsYouScreen.kt` (new): LazyColumn of all kinds — request/ask
     option buttons (★ suggested) + free-text answer field, wait rows with
     owner/reason/next + "▶ queue it" when dispatchable, stale-review with
     ✔ verify, stale-claim, failed/error with result snippet; action buttons
     ported 1:1 from board2 `actBtnsHtml`.
   - `ui/InboxScreen.kt` → thin delegate to `NeedsYouScreen`; `Modules.kt`
     tile retitled "Needs You — decisions, waits & failures".
   - Built `assembleDebug` on omen (JDK17 + ~/Android/Sdk), bumped to
     versionCode 3 / 0.2.1, installed via `ssh idc03` →
     `adb -s 100.92.65.6:5555 install -r` → **Success**; `dumpsys package`
     confirms versionCode=3 on device; app process (pid live) has no
     FATAL/AndroidRuntime in logcat.
   - Committed + pushed to github: `157aa1d` (module) + `9b19569` (version
     bump) on chaba-phone main.

## Caveat

The phone is PIN-locked (deviceLocked=1, trustState=UNTRUSTED) — I could not
unlock it for a visual check. Verified to process level: install Success,
package version confirmed, process alive, no crash. **Tony should open the
"Needs You" tile once to eyeball the render.** The data path is the same
`/board/needs-you` endpoint already proven live (20+ items).

## spec_coverage

    spec_coverage:
      - item: "1. CANONICAL WEB SURFACE — apps/needs-you/index.html static, verbatim board2 needs-you logic, all 6 kinds, /respond /action /comment writes, mobile-first dark"
        status: done
        note: "code committed in 49c9c320e5c (was live-uncommitted on idc03); 200 on idc02 + dell edges; needs_you() smoke-tested all 6 kinds"
      - item: "2. PWA IFRAME EVAL — embed apps/needs-you/ in phoneapp kanban PWA as tab/view; eval iframe UX vs native"
        status: done
        note: "re-verified live: phoneapp :8000/needs-you 200 iframe→dell edge, linked from /kanban; native module now exists as the eval's alternative"
      - item: "3. ANDROID NATIVE MODULE — chaba-phone NeedsYouScreen covering ALL needs-you kinds via /board/needs-you (not /board/attention), respond/action/verify writes"
        status: done
        note: "chaba-phone 157aa1d+9b19569 pushed; v0.2.1 installed on device (versionCode=3); process clean — visual check pending (phone locked)"

## Verify

- `curl -s https://idc02.taila0626a.ts.net/apps/needs-you/ | head` → 200 page
- `curl -s 'https://idc03.taila0626a.ts.net:10000/board/needs-you' | python3 -m json.tool | head` → items[]
- Phone: open Chaba App → "Needs You" tile (v0.2.1) — should list ~20 items
- `ssh idc03 '~/platform-tools/adb -s 100.92.65.6:5555 shell dumpsys package dev.chaba.phone.debug | grep versionCode'` → 3

lessons:
- Dispatch "done already" claims in card comms can be live-but-uncommitted on the idc03 served checkout — always check `git status` there before assuming work is durable; pulling the diff into your branch is the safe landing.
- chaba-phone canonical repo is tony-dell `~/CascadeProjects/chaba-phone` → github; omen `~/chaba-phone` is a stale-base build mirror (no github auth) — edit on omen for build, scp changed files to dell, commit+push there.
- Phone adb from omen shows `unauthorized` — adb install must go through `ssh idc03` (`~/platform-tools/adb`, not ~/Android/Sdk).
- Phone lockstate blocks visual verification: `deviceLocked=1` — verify installs via `dumpsys package` + pidof/logcat, and leave the eyeball check to Tony.
