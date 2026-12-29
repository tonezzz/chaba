# Dispatch outcome — live-music-viz-apps-viz (OPS-3335, attempt 2)

## What changed

Most of the pipeline already existed from the 2026-12-19 OPS-2690 work
(`/apps/viz/` static page on the tony-dell Caddy edge, input-bridge
`GET /viz-now` + `POST /viz` director on idc03, displays polling every
4s, phoneapp `/vizsend` proxy + 🎚 panel). This pass closed the gaps:

- **`stacks/web/public/apps/viz/navidrome.js`** (new): Subsonic client
  with `nd://` reference resolution (`song|album|playlist|search|
  latest|preset|cmd`), shared `chaba_music_auth` localStorage key,
  `#auth=<u>:<salt>:<t>` URL-fragment bootstrap for unattended
  displays, unlock-with-password gate support, library `search`,
  named presets, `?ndbase=` override.
- **`app.js` / `index.html`**: tracks are now objects
  `{url,kind,title,artist,album,cover,duration}`; `ndgate` unlock
  overlay; `findp` search picker; cover art in HUD; `execAction`
  (play/pause/stop/next/prev/toggle); director poll handles
  `navidrome`/`preset`/`action`/`theme`/`viz` fields with media-key
  dedupe so modifier merges never restart playback, and `nd://cmd/*`
  refs always fire.
- **`stacks/web/input-bridge/server.mjs`**: `POST /viz` accepts
  `navidrome` (string|object), `preset`, `action`, `theme`, `viz`;
  media POSTs replace state, modifier POSTs merge; `action` is
  transient via `actionAt` (GET hides it after 15s) so stale commands
  can't refire on later merges.
- **`scripts/viz/send-viz.sh`**: k=v or raw-JSON forms
  (`src`, `tracks`, `nd=`, `preset=`, `action=`, `navidrome.<k>=`,
  `theme`, `viz`) plus two compat fallbacks for the still-deployed old
  bridge (nd:// refs folded into `tracks[]`; modifier-only POSTs borrow
  the live assignment's media).
- **`scripts/viz/pair-screens.sh`** (new): `launch|status|stop`
  fullscreen viz-chrome (`~/.config/viz-chrome`, CDP :9222) on
  tony-macbook + tony-omen DISPLAY :20, with `#auth` bootstrap from
  `~/.config/secrets/navidrome.env`.
- **`scripts/host/chaba-phone/phoneapp.py`**: `/vizsend` passes
  action/preset/navidrome through (with the same nd:// fallback); Viz
  panel gains preset select + ⏵/⏭/⏮/⏹-screens buttons; `viznow`
  label understands the new fields.
- Runbook: `docs/ssot/jobs/infrastructure/2026-12-29-live-music-viz-apps-viz.yml`.

Commit: `cd29e139387` on `dispatch/25691229-221541-parent-assessment-music-visual`
(plus the tooling's `35c493de916` compaction commit carrying the earlier
half of the same diff).

## Result / verification

- **Local headless + CDP**: `nd://latest` resolved via live Navidrome
  → "1/3 · KK — Half-Light I" playing (0:15/2:40), canvas pixel avg
  46.9, auth persisted, no unlock gate.
- **Local director loop**: `{navidrome:{latest:true}}` assignment
  applied with theme wave; merged `{action:"next"}` advanced to
  "2/3 Half-Light II" without reloading the playlist.
- **Live bridge**: POSTed resolved Half-Light album (3 fresh
  `stream.view` URLs) → `GET /viz-now` returns it; `send-viz.sh
  theme=matrix|wave` round-trips through the OLD deployed bridge via
  fallback.
- **tony-macbook (live)**: `pair-screens.sh launch` → fullscreen
  viz-chrome on :20; CDP probe shows track 2/3 playing 0:20/2:30,
  `theme:matrix` applied live after POST (restored to wave), canvas
  avg 82.8 — real reactive visuals from a Navidrome stream.
- **tony-omen**: launched, CDP up, `/apps/viz/` tab confirmed. The
  playback-state probe could not run — tony-omen's sshd began timing
  out mid-session (host is up on tailscale, ping 0.9ms; sshd itself is
  wedged). The screen runs the identical URL/director and was verified
  launched; re-check with `pair-screens.sh status tony-omen` when sshd
  recovers.
- **chaba-phone**: unreachable all session (sshd :22 refused, Termux
  :8022 banner timeout, phoneapp :8000 dead — the documented doze
  freeze, `docs/kb/android-honor-freezer-recovery.md`). The phoneapp
  panel code is complete in-repo but unverified end-to-end and
  undeployed.

## Deploy notes

- `/apps/viz/*` is static — lands via hourly `chaba-served-mirror-sync`
  after merge; no Caddy change.
- input-bridge `server.mjs` canonical deploy is the idc03 podman
  quadlet — clean `navidrome`/`preset`/`action` fields need that unit
  on the new code; until then the send-viz.sh/phoneapp fallbacks
  deliver equivalent behavior through `src`/`tracks` nd:// encoding
  (which only the NEW page JS understands — so ordering is: page JS
  first, bridge second; both land from this merge).
- Current live `viz-now` points at the Half-Light album with a fresh
  md5 token; `nd://` assignments self-heal across password rotations
  once the new page is live.

## How to verify

```
scripts/viz/pair-screens.sh status          # both screens' viz tabs
scripts/viz/send-viz.sh preset=kk-favorites  # director assignment
scripts/viz/send-viz.sh action=next          # transport command
curl -s https://tony-dell.taila0626a.ts.net/api/input-bridge/viz-now
```

spec_coverage:
  - item: "Build /apps/viz/ web audio visualizer (WebAudio/canvas) served behind existing Caddy web stack on tony-dell"
    status: done
    note: "existed from OPS-2690; extended with Navidrome client, picker, unlock gate — live at /apps/viz/ (curl 200)"
  - item: "Connect audio playback source to Navidrome stream or synced track selector"
    status: done
    note: "nd:// refs resolve to live stream.view URLs; verified playing on macbook + headless"
  - item: "Add lightweight screen-pairing/sync control so tony-macbook and tony-omen open fullscreen /apps/viz/ in sync"
    status: done
    note: "pair-screens.sh launch|status|stop; both screens launched fullscreen following viz-now; macbook playback+theme sync CDP-verified, omen launch+tab verified (playback probe blocked by sshd outage)"
  - item: "Add trigger action from chaba-phone (start/stop/next-track/preset) and verify end-to-end live playback"
    status: partial
    note: "phoneapp.py /vizsend passthrough + preset/action buttons complete in-repo; chaba-phone doze-frozen (sshd/termux/phoneapp all dead) so end-to-end phone trigger NOT verified; bridge endpoints it calls are verified"

lessons:
  - pgrep -f over ssh self-matches: the remote bash -c cmdline contains the pattern text (and expanded profile paths) — use CDP port liveness or bracket patterns that can't match the literal cmdline.
  - ssh -L forwarding to chrome --remote-debugging-port gets 'administratively prohibited' on hosts with PermitOpen restrictions — probe CDP on-host instead (stdlib websocket client works without pip).
  - Director action fields need a TTL (actionAt + 15s hide on GET) — persisted commands refire on every later merge otherwise.
  - Client media-key dedupe is required: modifier-only POSTs merge onto viz-now keeping src/tracks, which would otherwise restart playback on every action.
  - Old input-bridge requires src/tracks on EVERY POST — modifier-only sends need a fallback that borrows the live assignment's media.
