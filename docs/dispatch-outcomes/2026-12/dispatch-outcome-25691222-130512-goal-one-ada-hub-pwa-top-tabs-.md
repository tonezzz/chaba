# Dispatch outcome — ada-hub-persona-media-pwa (ADA-3004)

Task: `25691222-130512-goal-one-ada-hub-pwa-top-tabs-` · runner tony-dell · branch `dispatch/25691222-130512-goal-one-ada-hub-pwa-top-tabs-` · commit `5705778b5bd` (pushed to origin).

## What changed

Continued from the v1 shell shipped by the earlier dispatch (`6e9f2e1f50e`). This session verified every live dependency, fixed real bugs in v1, and upgraded the hub:

- **`stacks/web/public/apps/ada/index.html` + `app.js`** — tab order now Voice | Chat | Music | Photos | Personas; Voice/Chat iframes lazy-load on first activation (`frameLoaded`); persona cards get live-status dots via fetch-then-`no-cors` ping of `<base>api/health` (persona APIs send no CORS headers — ping proves reachability only); Music tab gains a search bar (`search3`), Load-more pagination (`getAlbumList2` offsets), and album cover `<img>`; Photos tab rewritten for Immich v3 (`POST /api/search/metadata` — `GET /api/assets` is a 404 on v3.x), albums view, blob-fetched thumbnails, default base `/apps/immich` with legacy localStorage URL migration.
- **`docs/ssot/infrastructure/ssot.routes.yml`** — new `immich` proxy route `/apps/immich/* -> 100.72.146.39:2283` (edges tony-dell-web, idc02-web-srv). Required because Immich sends no CORS headers; API key stays client-side (device-entered, localStorage — nothing secret in page source).
- **`stacks/web/Caddyfile`** + regenerated `Caddyfile.generated`, `routes.json`, `ansible/files/idc02/web-srv/Caddyfile`, `ansible/files/tony-omen/web/Caddyfile` via `scripts/render-routes.py --caddy`.
- **`docs/ssot/apps/ssot.apps.ada-hub.yml`** — updated to describe shipped behavior.

## Live state verified this session

- `https://tony-dell.taila0626a.ts.net/apps/immich/api/server/ping` → **200 `{"res":"pong"}** (edge proxy live — caddy reload applied on tony-dell web container).
- Immich `POST /api/search/metadata` and `GET /api/albums` return real data through the proxy.
- Navidrome `search3`/`getAlbumList2`/`stream.view` verified same-origin with token auth; personas `/` + `chat.html` all 200 on idc03.
- `/apps/ada/app.js` on the edge still serves the **v1** file — new static code propagates only after this branch merges to master → idc03 served-checkout sync → tony-dell mirror sync (and idc02 `web-srv-sync`). Merge-sweep picks up pushed dispatch branches automatically.

## Found: infra bug (carded OPS-3014)

idc02's `web` container bind-mounts `~/web-srv/caddy/Caddyfile` as a **single file**. Ansible `copy` replaces the inode, so the mount has served the **Dec-12 inode** ever since — `podman exec web` shows md5 `f05d2e17`/mtime Dec 12 vs host `a8a3e13c`. Every `caddy-converge.yml` run since ~Dec 12 validated+reloaded the *stale* file and reported success — a silent no-op. The new `/apps/immich` route is on the host file but 404s on idc02 until the container is recreated. Carded as `web-srv-caddy-stale-bind-mount` (OPS-3014) with fix spec; tony-dell's mount currently md5-matches its mirror but has the same latent hazard.

## How to verify

1. After merge-sweep merges `dispatch/25691222-130512-goal-one-ada-hub-pwa-top-tabs-` and the hourly syncs run: `curl -s https://tony-dell.taila0626a.ts.net/apps/ada/app.js | grep -c search3` → >0.
2. `https://tony-dell.taila0626a.ts.net/apps/ada/` → tabs Voice|Chat|Music|Photos|Personas; enter kk Navidrome password once → search + play a track → 🎆 visualize opens `/apps/viz/`; Photos tab → enter Immich API key once → recents + albums grid.
3. Immich proxy: `curl https://tony-dell.taila0626a.ts.net/apps/immich/api/server/ping` → `{"res":"pong"}` (already live).

spec_coverage:
  - item: "P0 hub shell /apps/ada/ — tab bar, persona cards (health ping, name/avatar, set-active), deep-links, routes.yml + apps.yml"
    status: done
    note: "v1 shipped in 6e9f2e1f50e; this session added live-status dots, lazy iframes, tab reorder. Deep-links = persona PWAs embedded via iframe at their tailnet URLs."
  - item: "P1 Music tab — navidrome Subsonic client, album grid → tracklist → HTMLAudio queue, kk password once in localStorage, per-track visualize → /apps/viz/"
    status: done
    note: "app.js music client: search3 + getAlbumList2 pagination + covers + queue + viz link; token-only localStorage (ada_hub_navauth), raw password never persisted."
  - item: "P2 Photos tab — Immich REST with user API key, recent grid + album view, tailnet v1"
    status: done
    note: "Fixed v1 bugs (wrong endpoints, no CORS path): POST /api/search/metadata, /api/albums, blob thumbnails via new same-origin /apps/immich proxy; key in localStorage only."
  - item: "P3 Voice+Chat tabs — iframe embed persona PWA, chat reuses ada-chat-card"
    status: done
    note: "Zero new voice code; lazy iframe creation on tab activation."
  - item: "P4 hub-native ws voice client, cross-persona handoff, now-playing → viz/screens cast"
    status: not-done
    note: "Enumerated in spec BUILD but is the explicit next phase; iframe v1 satisfies DONE WHEN. Remainder belongs to a follow-up card."
  - item: "DONE WHEN — Tony opens /apps/ada/ on phone+macbook, switches personas, plays KK track with viz, browses Immich recents, all tailnet, no passwords in page source"
    status: partial
    note: "Code complete + pushed (5705778b5bd); edge proxy live. New static app.js awaits merge-sweep + mirror/web-srv sync before Tony sees it — see 'How to verify'. Auth model keeps secrets out of page source (tokens in localStorage only)."

lessons:
  - "Immich v3.x has no GET /api/assets — listing is POST /api/search/metadata {size,page,albumIds[]}; thumbnails are /api/assets/{id}/thumbnail?size=preview|thumbnail (size=full → 400)."
  - "Immich and the ada persona /api/health endpoints send NO CORS headers — any https-hosted client must go same-origin (edge proxy) or use fetch-then-no-cors reachability pings."
  - "Single-file bind mounts + atomic file replacement (ansible copy, likely git checkout) = container keeps serving the old inode forever; caddy validate+reload inside the container then validates stale config and lies green. Check md5 inside vs outside the container."
  - "Devin CLI compaction auto-commits the dirty worktree onto the dispatch branch with the full summary as the message — amend before pushing or git log gets polluted."
  - "idc02 public edge (ansible/files/idc02/caddy/Caddyfile) is hand-managed per-app handle blocks; the tailnet :443 surface is a separate :8088 catch-all that wholesale-proxies to web-srv :8099 — routes only need the web-srv Caddyfile."
