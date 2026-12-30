---
category: operations
---

# GEV upstream update — standard procedure

Registry entry: `ssot.procedures.yml` → `gev-upstream-update`.
Created 2026-12-25 from the real October/November upstream-sync and deploy
history (`gev-upstream-sync`, MED-0638) plus the current fork state assessment
on card `gev-upstream-update-procedure` / MED-3334.

This procedure updates God's Eye View (GEV) from the public upstream source
while preserving the local production customizations. It is deliberately a
reviewable merge/build/publish procedure, not a blind "pull latest and restart"
recipe: upstream moves fast and has rewritten the voice/tool surface before.

## Non-negotiable low-profile rule

**Never send anything to the upstream originator.** The upstream remote is a
read-only source. Do not push to it, open or comment on issues/PRs, react,
mention the upstream author, or use any upstream communication surface. A
plain `git fetch upstream` is enough; it is read-only and sends no review,
notification, or patch. All pushes go only to the Tony-controlled fork remote
(`origin`, currently `tonezzz/gods-eye-view`) and to `tonezzz/chaba` for the
deployed static bundle.

## Current topology (verified 2026-12-25)

- Source checkout: `~/gods-eye-view` on `tony-dell`.
- Fork remote: `origin = https://github.com/tonezzz/gods-eye-view.git`.
- Upstream read-only source:
  `upstream = https://github.com/bilawalsidhu/gods-eye-view.git`.
- Runtime/API constellation: idc02, not tony-dell:
  - `gev-gemini` websocket bridge `100.123.163.11:8789`
  - `gev-api` `100.123.163.11:4173`
  - `gev-cmd` `100.123.163.11:8790`
  - `gesture-relay` `100.123.163.11:8794`
- Static app source in chaba: `stacks/web/public/apps/gev/`.
- Static publish path: chaba git push → idc03 canonical checkout → idc02
  `web-srv-sync` mirror → idc02 web origin `/apps/gev/` → public
  `map3d.surf-thailand.com` through Cloudflare Access.
- Build runtime: upstream `package.json` currently requires Node
  `>=24.14 <25`; tony-dell already has `~/.local/node24/bin/node` v24.14.0
  and npm 11.9.0.

## What must be preserved

Before merging, inventory the fork-only commits and confirm which local
features they carry. As of the 2026-12-25 assessment the important local
customizations are:

- Gemini Live voice path (`src/voice/gevGeminiRealtime.js` and its wiring).
- Passive remote-control mode (`?remote=1`) used by casted screens.
- `capture_frame` / remote command support.
- Keyless/Nominatim geocode fallback behavior.
- Thai Flood Hub inundation layers and local layer registrations.
- Sorted registry order and small UI fixes such as the clean-view toggle.
- iOS browser-mode constraint: `apple-mobile-web-app-capable=no` and
  `mobile-web-app-capable=no`; getUserMedia does not work in the standalone
  home-screen PWA, so the page must open in mobile Safari.
- Post-build production patches codified in `scripts/gev/patch-gev-dist.sh`
  and `stacks/web/scripts/gev-patch-dist.mjs`.
- In-page tour/player support and the external `gev-cmd` command contract.

Do not silently adopt upstream's replacement voice/tool architecture if it
breaks the production Gemini bridge. The correct outcome is either:

1. our Gemini path reattached cleanly onto the new upstream architecture, or
2. an explicit documented decision to change the bridge/tool contract.

## 0. Card and scope

1. Use the driving kanban card. For the 2026-12-25 run this is
   `gev-upstream-update-procedure` / MED-3334.
2. Record the current fork/upstream SHAs and counts before touching the merge:

```bash
ssh tony-dell 'cd ~/gods-eye-view && \
  git fetch origin --prune && git fetch upstream --prune && \
  git rev-list --left-right --count origin/main...upstream/main && \
  git log --oneline --no-merges upstream/main..origin/main'
```

3. If the delta is thousands of commits, treat it as a major upgrade. Do not
   promise a same-session production deploy until the merge, tests, and build
   have passed.

## 1. Isolated source worktree

Never merge directly in the long-lived `~/gods-eye-view` checkout. Create a
dated worktree/branch on the build host:

```bash
ssh tony-dell 'cd ~/gods-eye-view && \
  git worktree add -b upstream-sync/YYYY-MM-DD \
    ~/gods-eye-view-upstream-YYYY-MM-DD origin/main'
cd ~/gods-eye-view-upstream-YYYY-MM-DD
```

Work in that branch. Pushes, if needed for review/backup, go to the fork's
`origin` only. Never push to `upstream`.

## 2. Merge upstream and resolve deliberately

```bash
git fetch upstream
git merge upstream/main
```

Prefer merge over rebase for these large syncs: the conflict resolution stays
reviewable as one merge commit and the fork's local feature commits remain
visible.

For each conflict, first classify it:

- upstream-only refactor → usually take upstream shape, then reattach our hook;
- local production feature → preserve behavior, not necessarily exact old code;
- generated/schema pin → regenerate instead of hand-editing if a generator
  exists;
- unclear voice/tool contract change → stop and document the decision on the
  card rather than shim silently.

Record conflict files and resolution rationale in the card/job evidence.

## 3. Dependencies and tests

Use Node 24 explicitly. Do not use the system Node if it is older than the
engine requirement.

```bash
export PATH="$HOME/.local/node24/bin:$PATH"
node --version   # expect v24.x, currently v24.14.0 on tony-dell
npm --version
npm ci           # or npm install only if package-lock genuinely changed
npm test
```

Compare test results with the pre-merge baseline and with any documented
expected failures. If upstream intentionally changed schemas/tool pins,
regenerate the pin/snapshot through the project's own tooling and record what
changed. Do not blanket-ignore failures.

Known tony-dell resource caveat: the very large `src/ui/contextPanel.test.mjs`
can hit Node's default approximately-2 GB old-space ceiling on this host even
when every assertion passes. The accepted verification pattern is to rerun that
one file with `node --max-old-space-size=4096 ... --test
src/ui/contextPanel.test.mjs`; record both the aggregate-suite OOM and the
isolated pass/fail counts in the evidence. A missing assertion, not merely the
OOM, remains a real failure.

Regenerate/check the Gemini bridge tool declaration snapshot when the tool
surface changed:

```bash
node ~/CascadeProjects/chaba/stacks/tony-dell/gev-gemini/tools-check.mjs \
  --config ~/gods-eye-view-upstream-YYYY-MM-DD/vite.config.js --write
node ~/CascadeProjects/chaba/stacks/tony-dell/gev-gemini/tools-check.mjs \
  --config ~/gods-eye-view-upstream-YYYY-MM-DD/vite.config.js
```

The committed `tools.json` must match the declarations the bridge will send.
If upstream's new camera/tool coverage makes old local bundle-only motions
obsolete, say so explicitly in the evidence.

## 4. Build and patch the dist

```bash
npm run build
cd ~/CascadeProjects/chaba   # or the chaba worktree carrying the patcher
scripts/gev/patch-gev-dist.sh ~/gods-eye-view-upstream-YYYY-MM-DD/dist
scripts/gev/patch-gev-dist.sh --check ~/gods-eye-view-upstream-YYYY-MM-DD/dist
```

The patcher is mandatory after every build. It handles:

- `/api/` → `/apps/gev/api/`, except the shared input-bridge service, whose
  canonical path remains `/api/input-bridge/`
- `/models/` → `/apps/gev/models/`
- iPad/iPhone MSAA guard
- root-local logo references (`/logo.svg`) rewritten under `/apps/gev/`
- `honest-fail.js` injection/staging
- voice playback verification through `stacks/web/scripts/gev-patch-dist.mjs`

New fork-local voice source should implement Gemini binary playback directly;
the dist patcher's legacy playback patches then verify as already applied. If
an old bundle shape still needs them, anchor drift is a real merge consequence:
update the patcher deliberately and run its repo-side checks; do not bypass it.

## 5. Non-spend verification before deploy

Do not use Gemini Live voice calls as a default verification gate — they can
spend quota. Use the non-spend checks first:

```bash
node stacks/web/input-bridge/gev-honest-fail-check.mjs
node stacks/web/input-bridge/gev-voice-check.mjs \
  --bundle=$HOME/gods-eye-view-upstream-YYYY-MM-DD/dist/assets/<entry>.js
python3 stacks/tony-dell/gev-gemini/audio-forward-check.py
```

Also inspect the built `dist/index.html` for the correct `/apps/gev/` asset
base, iOS mic capability metas, service-worker registration expectations, and
`honest-fail.js` injection.

## 6. Stage into chaba only after the build is green

Stage the patched dist into a chaba worktree, not the live/job checkout:

```bash
# vite-plugin-cesium follows the /apps/gev/ base and emits
# dist/apps/gev/cesium/, while index.html correctly references the deployed
# root /apps/gev/cesium/. Rehome that generated Cesium tree during staging;
# do not commit the nested dist/apps/gev/ prefix.
rsync -a --exclude='/apps/' \
  ~/gods-eye-view-upstream-YYYY-MM-DD/dist/ \
  /path/to/chaba-worktree/stacks/web/public/apps/gev/
rsync -a \
  ~/gods-eye-view-upstream-YYYY-MM-DD/dist/apps/gev/cesium/ \
  /path/to/chaba-worktree/stacks/web/public/apps/gev/cesium/
```

Do not use `rsync --delete` as the default. The staged app contains local
production assets that are not necessarily present in upstream dist — the
current example is `tours/` (including `tours/player.js`), and future local
event/layer assets may have the same property. First copy the new dist over
the staged tree, then inspect `git status` and remove only files proven to be
obsolete upstream-generated artifacts (typically old hashed `assets/*` files).
If a clean `--delete` sync is needed, build an explicit exclude list for every
locally maintained path first and review the dry-run deletions before applying
it.

Commit the static bundle separately from docs/procedure changes when practical:
one commit for procedure/catalog, one for the deployed GEV bundle. Push through
`scripts/git-safe-push.sh` or the normal PR path.

## 7. Publish and runtime verification

Static publication does not normally require restarting GEV services. It does
require the canonical publish path:

1. chaba commit lands on master/PR merge.
2. idc03 `chaba-repo-sync` pulls it into the canonical checkout.
3. idc02 `web-srv-sync` rsyncs `stacks/web/public/` into the web mirror.
4. Verify producer and consumer surfaces:

```bash
curl -sS -o /dev/null -w '%{http_code}\n' \
  https://idc02.taila0626a.ts.net/apps/gev/
curl -sS -o /dev/null -w '%{http_code}\n' \
  https://idc02.taila0626a.ts.net/apps/gev-cmd/command/health
curl -sS --resolve map3d.surf-thailand.com:443:45.136.236.190 \
  -o /dev/null -w '%{http_code}\n' \
  https://map3d.surf-thailand.com/apps/gev/
curl -sSI https://map3d.surf-thailand.com/apps/gev/ | head -5
```

Expected public behavior is a Cloudflare Access redirect for unauthenticated
public probes; direct-origin probes must still prove the vhost/upstream. A
human/browser check is required before calling the visual app verified.

If the upstream server runtime changed, update the idc02 API runtime as part
of the same publish. The static bundle and `gods-eye-view-api` are versioned
together: v0.4 endpoints such as `/api/layer-counts`, `/api/library/catalog`,
`/api/local-receivers/aircraft`, and `/api/google/tiles-token` are served by
plugins from the fork checkout, not by the static tree. The 2026-12-29 run
found that publishing the static bundle without this step leaves those API
paths as 404 even though the page renders.

Runtime update shape:

1. Keep `~/gods-eye-view` on idc02 at the same fork commit as the validated
   merge (`git fetch origin main && git pull --ff-only origin main`). Record
   the before/after commit. Never fetch or push the upstream originator from
   the production host; the fork remote is the only needed remote.
2. Install dependencies with the Node major required by `package.json`. For
   v0.4 on idc02 use the rootless container image directly:
   `podman run --rm -v /home/tony/gods-eye-view:/app:Z -w /app docker.io/library/node:24-alpine npm ci --no-audit --no-fund`.
3. Run the API from `docker.io/library/node:24-alpine` through the canonical
   quadlet `stacks/idc02/gods-eye-view-api/gods-eye-view-api.container`.
   Check for a stale hand-written `~/.config/systemd/user/gods-eye-view-api.service`:
   if present it shadows the quadlet-generated unit and must be moved aside
   (never deleted) before `systemctl --user daemon-reload`.
4. Preserve upstream's proxy hardening. For the idc02 rootless-podman web
   hop, the proxy peer seen by the API container is `10.0.2.100`; set
   `GEV_TRUSTED_PROXY_IPS=10.0.2.100`, set `GEV_ALLOWED_HOSTS` to the real
   edge hostnames, and set `GEV_KEY_SETUP_TRUSTED_PEERS=none` because this is
   a shared/proxied deployment. Caddy must pass `Host`, `X-Forwarded-For`,
   and `X-Forwarded-Proto` but strip `X-Forwarded-Host` and `Via` for
   `/apps/gev/api/*`; this is codified by `header_drops` on the `gev-api`
   route in `ssot.routes.yml` and emitted by `render-routes.py`.
5. Preflight the exact runtime in a temporary container on a loopback-only
   port before restarting production. Probe `/api/layer-counts`,
   `/api/library/catalog`, `/api/local-receivers/aircraft`, and
   `/api/google/tiles-token`. `/api/setup/status` intentionally refuses
   proxied/non-local provider-settings access; do not treat that refusal as
   an API failure.
6. After restart, verify through the real edge, not only loopback:
   `/apps/gev/api/layer-counts` should be 200 and `/apps/gev/api/library/catalog`
   should be 200. `geocode` may legitimately be 503 `NOMINATIM_DISABLED`;
   the browser keyless fallback is designed for that state.

If `tools.json` or bridge code changed, restart only the affected idc02 service
through the declared systemd/podman path, then re-check `/command/health`.
Service restarts are production operations: state rollback first and follow the
ansible-first/host-hygiene rules.

## 8. Evidence and rollback

File a job evidence document under `docs/ssot/jobs/gev/YYYY-MM-DD-*.yml` and a
board comment containing:

- before/after upstream and fork SHAs;
- upstream/fork commit counts;
- conflict files and resolution rationale;
- npm/node versions;
- test counts and any accepted failures;
- tools-check result;
- build hash / entry bundle filename;
- patcher check result;
- non-spend verification results;
- publish commit and consumer/producer curl evidence;
- rollback path.

Rollback depends on how far the run went:

- merge not pushed: delete the isolated worktree/branch; production untouched;
- fork branch pushed but not merged: close/delete the branch, production untouched;
- chaba static bundle merged: revert the bundle commit and repeat the normal
  publish path;
- service restarted: restart/redeploy the prior service definition only if the
  service itself changed; static rollback alone does not require a service
  restart.

## Common failure modes

- **Wrong Node version** — system Node may be 18/22 while upstream requires
  24. Use `~/.local/node24/bin` or provision a user-space Node; do not upgrade
  system packages ad hoc.
- **Schema-pin failures** — often intentional upstream tool/schema changes.
  Regenerate pins and record deltas; do not force green tests.
- **Voice patch anchor drift** — upstream rewrote the bundle shape. Update
  `stacks/web/scripts/gev-patch-dist.mjs` deliberately.
- **Accidental upstream contact** — stop. The correct remotes are read-only
  upstream fetch and fork-only pushes.
- **Static deletion of local assets** — upstream dist does not necessarily
  contain locally maintained tours/flood/event assets. Compare before using
  `rsync --delete`.
- **Status-only verification** — a 200 on `/apps/gev/` is not enough. Verify
  the command relay, direct-origin edge, public gated behavior, and browser
  rendering surface.
