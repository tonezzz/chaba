# Immich upgrade test procedure (con01)

Repeatable before/after checks for Immich upgrades on `con01` (rootless podman quadlets, gdrive-mounted library/import, slip-watch). Run from a host that can SSH to `con01` (or on `con01`). Keep secrets redacted; never print `~/.config/secrets/immich.env`.

## Scope / deployment facts
- Host: `con01` (tailnet `100.72.146.39`), service `immich-server` on `:2283` (loopback + tailnet).
- Quadlets (source of truth): `stacks/con01/immich-server/immich-server.container`, `stacks/con01/immich-machine-learning/immich-machine-learning.container`, `stacks/con01/immich-postgres/immich-postgres.container`, `stacks/con01/immich-redis/immich-redis.container`, `stacks/con01/immich/immich.network`.
- Host units: `immich-library.service` (rclone mount -> `~/immich-library`, media location `/data/library`), `immich-import.service` (-> `~/immich-import`, bound as `/import`).
- Job: `immich-slip-watch` (systemd timer, con01) uses `POST /api/search/metadata` + `GET /api/assets/{id}/original`.
- Other API consumers: chaba-phone (Honor) native DCIM -> Immich sync (`POST /api/assets`, dedicated API key `chaba-phone-dcim`; card `chaba-phone-dcim-native-immich-sync`); iPhone + Honor mobile apps on v3/v4; public edge via `immich-public-edge-photos`.
- Public edge: `https://photos.surf-thailand.com` (idc02 caddy -> oauth2-proxy :4182 -> con01 :2283, `/api` bypass).
- Secrets (names only): `~/.config/secrets/immich.env` (`DB_PASSWORD`, `POSTGRES_PASSWORD`, `IMMICH_ADMIN_EMAIL`, `IMMICH_ADMIN_PASSWORD`, `IMMICH_API_KEY`, `IMMICH_BASE_URL`).

## Before upgrade (baseline capture)
Record output to a timestamped backup dir (e.g. `~/.local/share/chaba-backups/immich-<ts>/`).

1. **Backup artifacts (required before disruptive step)**
   - Copy live quadlets/units: `~/.config/containers/systemd/immich*.{container,network}` and `~/.config/systemd/user/immich*.service*`.
   - Record running images: `podman ps --format "{{.Names}} {{.Image}} {{.ID}}" | grep immich`.
   - DB dump: `podman exec immich-postgres pg_dumpall -U postgres | gzip > pg_dumpall.sql.gz`.
2. **Runtime baseline**
   - Containers/images/health: `podman ps --format "{{.Names}} | {{.Image}} | {{.Status}}" | grep immich`
   - Units active: `immich-server.service immich-machine-learning.service immich-postgres.service immich-redis.service immich-library.service immich-import.service`
   - Mounts present: `mountpoint ~/immich-library ~/immich-import`
   - API: `GET /api/server/ping` => `{"res":"pong"}`, `GET /api/server/version`.
3. **Data baseline (DB, read-only)**
   - `podman exec immich-postgres psql -U postgres -d immich -t -A -c "select 'assets',count(*) from asset;" -c "select 'photos',count(*) from asset where type='IMAGE';" -c "select 'videos',count(*) from asset where type='VIDEO';" -c "select 'libraries',count(*) from library;" -c "select 'users',count(*) from \"user\";" -c "select 'albums',count(*) from album;"`
4. **Functional baseline (API key from env, do not echo)**
   - Search shape: `POST /api/search/metadata` with `{"type":"IMAGE","size":1,"page":1}`; confirm response has `assets.items` (and note `nextPage`/`nextCursor`).
   - Albums reachable: `GET /api/albums` returns list.
   - (If key permits) libraries/stats endpoints; otherwise rely on DB counts.
5. **Mount visibility inside container**
   - `podman exec immich-server ls /import | head` and `ls /data/library | head` (non-empty/mounted dirs).
6. **Slip-watch baseline**
   - `systemctl --user is-active immich-slip-watch.timer` and recent journal (`journalctl --user -u immich-slip-watch.service -n 20 --no-pager`) for last result.

## Upgrade (disruptive; explicit approval required)
- Update quadlet image tags in repo (`stacks/con01/immich-*`), converge/copy quadlets, `systemctl --user daemon-reload`.
- Pull images, then restart in order: `immich-machine-learning.service`, then `immich-server.service` (leave postgres/redis/library/import untouched unless the plan includes them).
- For major DB image upgrades follow the upstream migration (backup + upgrade image) in a planned window.

## After upgrade (verify)
Run the same checks as baseline and confirm:

1. **Health/runtime**
   - All 4 containers Up/healthy; server+ML on expected new version tag; postgres/redis unchanged (unless planned).
   - Units active; `~/immich-library` and `~/immich-import` still mounted; timer active.
2. **API**
   - `GET /api/server/ping` = 200 pong; `GET /api/server/version` = expected version.
   - Local and tailnet ping both 200 (`http://127.0.0.1:2283` and `http://100.72.146.39:2283`).
3. **Migrations/logs**
   - `podman logs --since 10m immich-server | egrep -i "error|fail|migration"` shows migrations succeeded / no fatal errors.
4. **Data integrity (must match baseline)**
   - DB counts (assets/photos/videos/libraries/users/albums) unchanged.
5. **Functional**
   - `POST /api/search/metadata` works; response still contains `assets.items` (slip-watch depends on this). Note `nextPage`/`nextCursor` shape.
   - `GET /api/albums` works.
   - If DCIM sync is in scope: `POST /api/assets` still accepts the chaba-phone upload shape (verify with a test asset or next WorkManager run).
   - `/import` and `/data/library` visible inside server container.
6. **Integrations**
   - `immich-slip-watch.timer` active; optionally run one manual pass (`systemctl --user start immich-slip-watch.service`) and confirm it completes without API/shape errors.
   - Web UI loads (tailnet / public edge). Mobile app connects (note: v4 server requires mobile app v3/v4).
7. **Public edge (if in scope)**
   - `https://photos.surf-thailand.com` responds (expect OAuth gate/redirect) and `/api/server/ping` path behaves as designed (edge bypasses `/api` to app).

## Pass criteria
- New version reported by API, containers healthy, mounts intact.
- DB counts unchanged vs baseline.
- Search-metadata + albums API work (slip-watch contract intact).
- No migration errors; slip-watch timer active.

## Rollback
- Restore backed-up quadlets/units, `systemctl --user daemon-reload`, restart services on previous images.
- If DB was migrated and broken, restore `pg_dumpall.sql.gz` into the postgres volume (service stopped) and start previous images.
- Re-run the "After upgrade" checks on the rolled-back version.

## This run (2026-12-24, v3.4.2 -> v4.0.1, pg14 kept)
- Pre: backup at `con01:/home/tony/.local/share/chaba-backups/immich-20261224-073929/` (quadlets+units+container list+`pg_dumpall.sql.gz` 28M). Pre images: server/ML `v3.4.2`, postgres `14-vectorchord0.4.3-pgvectors0.2.0`, valkey `9`.
- Post (verified): server/ML `v4.0.1` Up; postgres/redis unchanged Up/healthy; units active; library/import mounted; local+tailnet ping 200; version `4.0.1`.
- DB counts (post): assets=2543, photos=2259, videos=284, libraries=1, users=1, albums=44.
- Functional: search-metadata returns `assets.items` + `nextPage` + `nextCursor`; albums=44; `/import` and `/data/library` visible in container.
- Migrations: succeeded (server logs), no fatal errors; slip-watch timer active.
- Note: repo quadlet files were updated to match deployed v4.0.1 (were briefly drifted; fixed). Committed + pushed.

## Second run (2026-12-25, Postgres 14-vectorchord0.4.3 -> 19-vectorchord1.5.0, server stays v4.0.1)
- Pre: fresh backup at `con01:/home/tony/.local/share/chaba-backups/immich-pg19-20261225-100956/` (quadlets+network+container list+`pg_dumpall.sql.gz` 27M); DB 168 MB, `data_checksums=on`, 132G free.
- Upgrade: `immich-server` stopped, `immich-postgres` quadlet switched to `ghcr.io/immich-app/postgres:19-vectorchord1.5.0-upgrade`; `pg_upgrade` 14 -> 19 succeeded in ~60s, old cluster archived at `/var/lib/postgresql/data/14.bak`; then switched to stable `19-vectorchord1.5.0` image (per upstream warning to drop `-upgrade`) and restarted postgres+server.
- Post (verified): PostgreSQL 19.0, extensions `vchord|1.5.0` + `vector|0.8.1`; Immich recreated VectorChord extension and reindexed `clip_index` (2384 rows) + `face_index` (547 rows); all migrations succeeded; `immich-server` v4.0.1 Up, local+tailnet ping 200.
- DB counts (post): assets=2560, photos=2276, videos=284, libraries=1, users=1, albums=48 (growth vs Dec 24 baseline from normal phone sync — no loss).
- Functional: search-metadata returns `assets.items` + `nextPage` + `nextCursor`; albums API OK (48); `immich-slip-watch.timer` active; two mobile sessions report `appVersion: 4.0.1`.
- Rollback path: `14.bak` inside postgres volume + `pg_dumpall.sql.gz` backup; restore quadlet to previous PG image after moving `14.bak` contents back (per upgrade log instructions).
- Related cards checked: `immich-public-edge-photos`, `chaba-phone-dcim-native-immich-sync`, `phone-node-chaba`, archived `iphone-slip-ingest-immich`. No card exists for the PG upgrade itself.
