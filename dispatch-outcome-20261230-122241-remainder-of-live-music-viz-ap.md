# Dispatch outcome — live-music-viz-apps-viz-spec-gap (OPS-3335 remainder)

## What changed

Closed the last uncovered spec item: **chaba-phone trigger (start/stop/
next-track/preset) + end-to-end live playback verification.** All code
was already merged by the parent dispatch (cd29e139387); this pass did
the two pending deploys and the live verification.

**Deploys (live infra):**

- **input-bridge → idc03**: copied repo `stacks/web/input-bridge/
  server.mjs` (md5 4b0ee19f…) over `~/apps/input-bridge/server.mjs`
  (timestamped .bak kept), `systemctl --user restart
  input-bridge.service`. The quadlet mounts `~/apps/input-bridge`, NOT
  the repo checkout — the running bridge was still the pre-OPS-3335
  build (`POST /viz {preset}` → "src or tracks required"). Now
  `preset`/`action`/`navidrome` fields are native; `action` is
  transient (actionAt, hidden from GET after 15s) — verified.
- **phoneapp.py → chaba-phone**: governed deploy via
  `ansible/playbooks/phone-node.yml -e phone_action=deploy-app
  -e phone_apply=true -e card_id=live-music-viz-apps-viz-spec-gap
  --limit idc03` — sha256-verified on-device, svc.sh respawn, :8000
  answering. The 🎚 Viz panel on /kanban now has the preset select +
  ⏵/⏭/⏮/⏹-screens buttons, and `/api/vizsend` passes
  action/preset/navidrome natively (previously src-only).

**Phone recovery (was the blocker):** chaba-phone sshd :8022 had been
dead ~6h while phoneapp :8000 stayed alive; adb wireless-debugging
endpoint was also down (`ep=none` in phone-watchdog). Revived via the
nest-agent command channel: posted `phone-cmd: exec …sshd -D -e` as a
comment on card `honor-phone-devnest-edge-eval`; nest-agent ran it on
its ~2-min poll, sshd came up, idc03's phone-watchdog then detected
`ssh fail->ok` and ran `start-all.sh` itself (canonical svc.sh state
restored). This is a reusable recovery path when adb is dead but
nest-agent lives — see lessons.

**Screen relaunch:** viz-chrome was not running on either display
(omen had rebooted; macbook's chrome had exited). Relaunched via
`pair-screens.sh`. First launch from con01 silently produced displays
playing the 3 committed SAMPLE mp3s with the ndgate unlock overlay
visible — con01 lacks `~/.config/secrets/navidrome.env`, so no `#auth`
fragment was bootstrapped and every nd:// resolve threw "navidrome
locked". Relaunched from **tony-dell** (has the env) → both displays
authed (`ndgate:none`) and playing real Navidrome tracks in sync.

## Result / verification (all live, this session)

End-to-end chain: `chaba-phone /api/vizsend` → phoneapp proxies →
`POST tony-dell…/api/input-bridge/viz` → `viz-now.json` → both
`?dir=` displays poll every 4s.

On REAL Navidrome playback (new phoneapp + new bridge):

- `preset=golden-hour` → both screens "1/11 · KK — Golden Hour",
  meta identical (0:21/1:00), ndgate none, canvas rendering.
- `action=next` → both screens advanced to "2/11 · KK — Peak Hour"
  (0:09 vs 0:11 — normal ~2s poll skew).
- `preset=night-drive` → "1/16 · KK — Night Freight" playing.
- `action=prev` on omen → "3/3 → 2/3" advance confirmed.

Earlier same-session matrix through the OLD deployed phoneapp (src +
nd:// encoding, before redeploy): preset night-drive, prev, next,
pause (position frozen across 3s), stop, play (resume, ⏸ state) — all
fired from `http://100.92.65.6:8000/api/vizsend` and followed on both
screens.

Bridge native-field checks: `POST /viz {preset}` → 200 + viz-now
`{preset}`; `{action:"next"}` merges transiently (action hidden after
15s, actionAt remains); `{navidrome:{latest:true}}` → media replace,
displays re-resolve client-side.

## Files changed (worktree)

- `docs/ssot/jobs/infrastructure/2026-12-29-live-music-viz-apps-viz.yml`
  — added `remainder_2026-12-30` block: deploys, phone recovery path,
  verification evidence, ops notes (navidrome.env host requirement,
  omen disk-full risk).

No code changes needed — everything was already merged upstream.

## How to verify

```
# phone-side trigger (from anywhere on tailnet):
curl -X POST http://100.92.65.6:8000/api/vizsend \
  -H 'Content-Type: application/json' -d '{"preset":"golden-hour"}'
curl -X POST http://100.92.65.6:8000/api/vizsend \
  -H 'Content-Type: application/json' -d '{"action":"next"}'

# director state:
curl -s https://tony-dell.taila0626a.ts.net/api/input-bridge/viz-now

# screens:
ssh tony-dell 'cd ~/CascadeProjects/chaba && ./scripts/viz/pair-screens.sh status'
# (run pair-screens.sh FROM tony-dell — needs navidrome.env for #auth)
```

spec_coverage:
  - item: "Add trigger action from chaba-phone (start/stop/next-track/preset) and verify end-to-end live playback"
    status: done
    note: "new phoneapp.py deployed (phone-node deploy-app, sha256-verified) — /api/vizsend native action/preset/navidrome + 🎚 panel buttons live; end-to-end verified on real Navidrome playback: preset golden-hour/night-drive, action next/prev from the phone advanced both screens in sync ('1/11 KK — Golden Hour' -> '2/11 KK — Peak Hour' -> '1/16 KK — Night Freight'); pause/stop/play also verified via nd:// path on old build"

lessons:
  - input-bridge deploy is NOT the repo checkout — the quadlet mounts `~/apps/input-bridge` on idc03; repo sync alone leaves the old bridge running. Check `md5sum ~/apps/input-bridge/server.mjs` vs repo before assuming deploy.
  - pair-screens.sh MUST run on a host with `~/.config/secrets/navidrome.env` (tony-dell) — without it the #auth fragment is empty, displays silently fall back to sample mp3s with ndgate overlay up while everything looks "playing".
  - chaba-phone sshd can be revived without adb: nest-agent's `phone-cmd: exec` channel (comment `phone-cmd: exec <cmd>` on card honor-phone-devnest-edge-eval, ~2min poll) runs arbitrary Termux shell — `sshd -D -e` brought ssh back; watchdog then ran start-all.sh itself.
  - phoneapp vizsend on old builds only accepts `src` — `nd://preset/X` and `nd://cmd/<action>` refs in src cover every trigger until the new build deploys.
  - CDP probe via /json + Runtime.evaluate works headless on the screens; `#meta` currentTime sampling is the reliable play/pause signal (HUD playBtn lags).
