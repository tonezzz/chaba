# dispatch-outcome — verify-after-act for GEV casts (gev-screens)

## Result: DONE — verified live, codified in a repeatable check + runbook

A cast tool returning `ok` is not evidence — this session made the
verify-after-act rule for `/apps/gev/` casts executable and documented.

## What was verified live (screen 6, vcast-real@idc02)

- **Cast → state read**: `nav /apps/gev/` delivered, then `/displays`
  reported `state=nav` + `state_detail "0:.../apps/gev/ | p0:frame-ok"`
  (iframe onload = render proof) and `GET /apps/gev-cmd/command/health`
  showed a passive remote `{screen:6, pane:0}` — two independent ground
  truths.
- **Snapshot contract**: `snap-request` → `/frame` answers
  `uncapturable-iframe` for nav casts (expected — cross-origin iframe
  pixels can't be read); the `detail` field carries the live iframe src
  incl. `screen=6&pane=0`, which is the available evidence.
- **Displaced-content path** (ada-pi feafff7): camwall nav over the GEV
  pane flipped both ground truths within ~3s — state_detail → camwall,
  GEV remote dropped. This is the read cast_to_screen turns into the
  displaced note + split/PiP suggestion.
- **Split/PiP remediation**: `layout {panes:2, mode:pip}` + per-pane navs
  → `panes:2`, `p0:frame-ok p1:frame-ok`, remote `{6,0}` re-registered.
- **apps-v6 stale-cache**: deployed `/apps/sw.js` matches repo — no fetch
  listener, purges all `apps-*` caches on activate (the 2026-10-04
  self-heal); vcast sw correctly uses the `vcast-*` namespace.
- Screen restored to `idle` afterwards.

## Finding (deploy drift — needs a pull, not deployed here)

Live serves `/apps/vcast/sw.js` with `CACHE_NAME=vcast-v2` while master
has the v3 rework (2026-10-06 sw-hls-audit: network-first + old-cache
deletion). The live checkout `chaba-tony-dell` is behind origin/master.
Flagged on the card; dispatch rules forbid deploying.

## Deliverables (commit e7c564f2 on dispatch/20261006-101400-…)

- `stacks/web/input-bridge/gev-cast-verify.mjs` — live check, 14 checks:
  cast→state-read (both ground truths), snapshot contract, displaced
  path, pip remediation, idle restore, sw.js purge + repo-vs-deployed
  drift WARN. Ran twice live: 14/14 PASS, exit 0.
- `docs/runbooks/vcast-gev-verify-after-act.md` — ground truths,
  snapshot contract, displaced-content tool contract, apps-v6 case.
- `docs/ssot/jobs/gev/2026-10-06-gev-cast-verify-after-act.yml` — job
  lifecycle (planning/processing/followup/report).
- `docs/ssot/ssot.runbooks.yml` — registry entry (verified 2026-10-06).
- `docs/ssot/apps/ssot.apps.gev.yml` — remote {screen,pane} registration
  + verify-after-act requirement.
- `docs/ssot/apps/ssot.apps.vcast.yml` — Testing: added the check.

## How to verify

```bash
node stacks/web/input-bridge/gev-cast-verify.mjs          # screen 6
node stacks/web/input-bridge/gev-cast-verify.mjs --screen 7
```

Needs a connected vcast display on the target screen (lab screens 6-9 on
idc02, headless 2/4). Exit 0 = verified; WARN lines are deploy-drift
notices, FAIL = evidence missing.
