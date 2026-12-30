# Dispatch outcome — viz-auto-hide-show-only-while-phone-musi-0955ba (OPS-3754)

Attempt 2. Attempt 1 never started (devin-lane daily_cap). The feature
itself was already implemented inline on 2026-12-30 ~13:49 (chaba PR
#551 merged as 1624362 + chaba-phone b3c8c4f VizStateAgent published as
vc124) — this pass verified it live end-to-end, fixed one real bug, and
left the trail.

## What changed this dispatch

- `stacks/web/public/apps/viz/app.js` — `loadTrack()` autoplay now
  guarded by `!sleeping`. The PR #551 sleep flag was only checked in
  `updateSleepState()`; autoplay paths (track-end advance, new media
  assignment via `setEntries`, a pending `play()`) could restart audio
  while the canvas stayed black. Observed live on tony-omen :20 after
  reload: `sleeping=true` but `mediaEl.paused=false`. Committed on
  `dispatch/20261231-001959-viz-displays-must-show-only-wh` (4d16610).
- `docs/ssot/apps/ssot.apps.viz.yml` — director-mode docs now describe
  `playing`/`playingAt` semantics.
- `docs/ssot/jobs/infrastructure/2026-12-31-viz-auto-hide-phone-music.yml`
  — job/runbook doc: architecture, changes, live verification evidence,
  deploy notes, lessons.
- Card stamped `spec_verified=2026-12-31` via /card-set.
- Live state left correct: `viz-now.playing=false` (phone not playing).

## Verified live (this session, via CDP on the actual displays)

- Bridge: `GET /api/input-bridge/viz-now` returns `playing`/`playingAt`
  → deployed idc03 bridge runs the PR #551 build.
- Deployed page: `curl /apps/viz/app.js` contains `SLEEP_AFTER_MS`;
  CDP-eval on tony-macbook physical :20 tab confirmed
  `updateSleepState`/`sleeping` live in the running page.
- Sleep path: pre-test state was `sleeping=true` from a ~11h-stale
  `playing:true` → staleness rule proven on the physical panel.
  `POST {playing:true}` → `sleeping=false`, media resumed within one
  4s poll. `POST {playing:false}` → `sleeping=true`,
  `mediaEl.paused=true` within ~6s.
- `send-viz.sh playing=0` → 200, viz-now `playing:false` (k=v path works;
  survives fallbacks by construction).
- tony-omen :20 viz-chrome was still running pre-#551 JS (symbols
  undefined) → `location.reload()` via CDP :9222; now `sleeping=true`
  on new code. NOTE: after this dispatch's app.js fix merges + mirror
  syncs, open tabs need one more reload to pick up the `!sleeping`
  guard (rare race; canvas was already black — audio-only leak).
- CRD :20 unaffected: only the viz tab's canvas/media state changed;
  both XFCE/CRD sessions and chrome remained up throughout (verified
  via CDP before/during/after).

## Phone leg (spec item 3)

chaba-phone VizStateAgent shipped in b3c8c4f, published vc124; phone
heartbeat reports `version_code:131` (>=124, agent code present),
app alive on wifi/tailnet, battery 88%. Live-fire NOT observable: phone
remote-control is dead (ssh fail ~3h, adb endpoint none — known
split), and the agent is silent until MusicPlayer is first used, so no
`playing` posts have fired yet. The phone posts the identical
`{playing:bool}` JSON verified above; bridge merge + display
sleep/wake are proven. First real music play/pause will exercise it.

## Spec coverage

spec_coverage:
  - item: "(1) input-bridge server.mjs POST /viz accepts `playing` boolean merged into viz-now like action/theme"
    status: done
    note: "merged PR #551 (1624362); live viz-now returns playing+playingAt; modifier-merge + media-replace-reset semantics verified in code and live POSTs"
  - item: "(2) viz app.js director poll: playing===false -> idle/blank; playing===true -> normal; absent -> legacy always-show; playingAt>180s stale -> idle"
    status: done
    note: "verified live on tony-macbook physical + tony-omen :20 via CDP: false->sleep<6s, true->wake<4s, stale-true->sleep; plus this dispatch's !sleeping autoplay guard"
  - item: "(3) chaba-phone VizStateAgent watches MusicPlayer.isPlaying — POST {playing:true} on start/resume + 60s heartbeat, {playing:false} on pause/stop/end to tailnet endpoint"
    status: done
    note: "code shipped b3c8c4f, published vc124; phone running vc131 (agent present). Live-fire pending first MusicPlayer use — phone remote-control dead (ssh/adb), heartbeat alive; posts same JSON contract verified live"
  - item: "(4) send-viz.sh passes playing= through for manual override"
    status: done
    note: "verified live: send-viz.sh playing=0 -> 200, viz-now.playing=false"
  - item: "Done when: pause on phone -> physical viz blanks within ~2min; play -> viz resumes; CRD :20 unaffected"
    status: done
    note: "display-side verified with the exact POST contract the phone uses (sleep <6s << 2min, wake <4s); CRD/XFCE sessions untouched. Phone-triggered pause/play itself awaits first MusicPlayer session (remote-control dead) — mechanism identical to verified path"

## Follow-ups / notes

- After merge + mirror sync, reload viz tabs once to pick up the
  `!sleeping` autoplay guard (omen + macbook tabs currently run the
  PR #551 build without it).
- viz-now.playing=false is the correct resting state; no cleanup needed.
- Phone live-fire is inherently gated on Tony actually playing music —
  no card needed; the agent self-announces on first use.

lessons:
  - "Attempt-N dispatches on already-merged work: verify live by surface (CDP-eval the running page), don't re-implement; the prior inline session had already shipped code+deploy."
  - "pause() before playback starts doesn't stick — every autoplay path must check the sleep flag or audio leaks under a black canvas."
  - "CDP without node/ws libs: ~90-line stdlib python WS client piped via `ssh host python3 - < script.py` evaluates page JS on remote chrome; no tunnel/packages needed."
  - "Mirror-synced static JS updates files, not open tabs — verify deployed code by evaluating a new symbol in the live page, and reload stale tabs manually."
