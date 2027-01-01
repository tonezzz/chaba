# gev-tours — tour format + player + checkpoint reporting

Card: `gev-tours` (HELD: gods-eye-view repo not dispatchable — same workaround as
gev-map: patch the checked-in statics/bundle in this worktree, flag source_port).

## What changed

- **Tour format spec** — `docs/ssot/jobs/gev/2026-10-06-gev-tour-format.yml`.
  Ordered `stops[]` (each stop = a checkpoint, unique `id`); targeting via
  `lat`/`lon` (explicit camera-position leg), `locationId` (city preset, routed
  through `fly_to_location`), or `query` (geocoded); per-stop `dwellS`,
  `camera {heightM|rangeM, headingDeg, pitchDeg, durationS}`, `narration`
  (string or `{en,th,...}`), `annotate` (annotate_map on arrival).
- **Player** — `stacks/web/public/apps/gev/tours/player.js` (plain script, no
  bundle rebuild needed for the player itself). `play_tour` acks immediately
  and plays detached; per stop: fly leg → `checkpoint` (append-on-arrival,
  strictly ordered) → dwell → narration captions. `stop_tour` cancels.
  `tour_status` returns `{state, current, checkpoints[]}`.
- **Bundle splice** — `assets/index-D8kXv0di.js`: one clause before the
  `Unknown GEV tool` throw delegating `play_tour|stop_tour|tour_status` to
  `window.__gevTourCmd`. Works on voice AND remote channels (both funnel
  through the same dispatcher). Parses clean (`node --check` as .mjs);
  verified as the only change vs HEAD.
- **index.html** — loads `tours/player.js`; early remote channel gained
  `window.__gevTourEmit` wrapping player events as `{type:'tour_event',
  screen,pane,...}` ws frames.
- **Bridge** — `stacks/tony-dell/gev-gemini/bridge.py`: remote handler records
  `tour_event` frames into a 2000-deep ring buffer; new
  `GET /command/events?since=N&limit=M` returns them with a monotonic `n`.
- **tools.json** — `play_tour`, `stop_tour`, `tour_status` declarations (31
  total) so voice can drive tours too.
- **Flagship tour** — `tours/london-icons.json` + `tours/index.json` manifest:
  London overview (`locationId` leg) then 5 lat/lon legs east→west along the
  Thames (Tower Bridge → Shard → Gherkin → St Paul's → Big Ben), EN+TH
  narration, ~62s.
- **Verify script** — `stacks/web/input-bridge/gev-tour-verify.mjs`: casts GEV
  to a screen, plays the tour via `/command`, polls `tour_status` asserting
  checkpoints extend append-only and end == expected stop ids in order, then
  cross-checks the bridge `/command/events` stream (WARN if the deployed
  bridge predates it).

## Checkpoint contract

A scenario verifies playback by asserting `checkpoint` entries arrive
seq=0..N-1 in order (via `tour_status` polls and/or the event stream), then
`tour_end {state: done}`.

## Verified / not verified

- Player smoke-tested in a node harness (stubbed Cesium/document/ws): 6
  checkpoints in order, `locationId` leg through `fly_to_location
  waitForArrival`, detached ack, `stop_tour` → `stopped`, bad id → `ok:false`.
- All files parse; `ssot-validate-all.mjs` clean (1455 files, 0 errors).
- NOT run live: dispatch mode forbids deploys; the checked-in statics only go
  live on a stacks/web deploy and the bridge endpoint needs a gev-gemini image
  rebuild. `tour_status` polling works without the bridge change.

## How to verify after deploy

`node stacks/web/input-bridge/gev-tour-verify.mjs --screen 6`

## Source port

gods-eye-view source is outside the worktree with no pushable remote — the
bundle splice must be ported to source (dispatch chain + GEV_REALTIME_TOOLS)
before the next source rebuild, else it's lost. Details in the job yml
`source_port` section.
