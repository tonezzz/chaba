# Dispatch outcome — gev-tours (2026-10-06)

## What was asked

Card `gev-tours`: define a tour format (ordered waypoints — locationId or
lat/lon — dwell time per stop, narration cues), implement one flagship
route end-to-end, and report checkpoints reached in order so a scenario
can verify playback. Card was spec'd HELD because `~/gods-eye-view` is
not dispatchable (no pushable remote, not in dispatch-repos.conf).

## Key finding

The hold doesn't block this card. `stacks/tony-dell/gev-gemini/bridge.py`
already exposes `POST /apps/gev-cmd/command {name, args, screen, pane,
wait}` which pushes `function_call` frames to registered passive GEV
remotes and collects their `tool_response` frames; `fly_to_location`
honors `waitForArrival` and returns `arrived:true`. That is the entire
playback primitive — the tour runner lives in chaba and the app repo
needed zero changes.

## Deliverables (commit 4784408a on the dispatch branch)

- `stacks/web/input-bridge/gev-tour.mjs` — runner: validates the tour
  file, preflights the remote registration, plays stops sequentially
  with three-way arrival verification (tool_response / view_state poll /
  coord_match for >10 s flights past the bridge's 10 s wait cap), draws
  narration cues as `annotate_map` labels at each stop, dwells, and
  writes a machine-readable checkpoint report (`{seq, id, arrived,
  verification, dispatched_at, reached_at}` per stop +
  `reached_in_order`/`ok` top-level). Flags: `--dry-run`,
  `--dwell-scale`, `--arrival-timeout`, `--stop-on-fail`, `--report`.
- `stacks/web/input-bridge/tours/world-landmarks.json` — flagship route,
  7 stops exercising all target forms: query (Bangkok, Eiffel Tower),
  locationId (dubai, london, nyc), lat/lon (Golden Gate), plus a
  non-flight `zoom_to_globe` finale.
- `stacks/web/input-bridge/gev-tour-selftest.mjs` — stub-relay suite:
  24 checks (happy path ordering/monotonicity/narration, stuck-stop
  honest failure, no-remote refusal, dry-run).
- `docs/runbooks/gev-tours.md` — format table + checkpoint contract +
  author instructions; registered in `docs/ssot/ssot.runbooks.yml`;
  Testing entry added to `docs/ssot/apps/ssot.apps.gev.yml`.
- `docs/ssot/jobs/gev/2026-10-06-gev-tours-format.yml` — job record.
- `reports/gev-tour-world-landmarks-20261006.json` — live-run report
  artifact.

## Result / how verified

- Selftest: `node stacks/web/input-bridge/gev-tour-selftest.mjs` → 24/24
  PASS.
- **Live**: cast `/apps/gev/` to vcast-real-6 (relay screen 1), ran the
  flagship tour `--dwell-scale 0.5` → PASS, 7/7 checkpoints reached in
  order, 70.5 s, all fly stops verified via tool_response; screen
  restored to idle. Report at `reports/gev-tour-world-landmarks-20261006.json`.

## Notes for follow-up

- `gev-scenarios` can now verify playback by running gev-tour.mjs and
  asserting `report.ok && report.reached_in_order`.
- Narration is a visual cue (map label + report text); spoken narration
  would need a Gemini turn on a voice client — deferred, noted in the
  runbook.
- One real bug class caught by the selftest: `spawnSync` blocks the
  event loop so an in-process stub server can never answer — the suite
  uses async `spawn`.
