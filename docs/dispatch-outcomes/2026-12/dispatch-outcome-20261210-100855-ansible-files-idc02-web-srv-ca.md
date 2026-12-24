# Dispatch outcome — conformance-idc02-web-srv-caddyfile-wear-5997c2

## What changed

Chose the **emitter** fix (card's first option): `ansible/files/idc02/web-srv/Caddyfile`
is now genuinely generated from `docs/ssot/infrastructure/ssot.routes.yml` —
the GENERATED banner is true.

- `scripts/render-routes.py`: new `CADDY_SURFACES` registry keyed by ssot.routes.yml
  edge names. `--caddy` emits every surface; `--caddy=<surface>` emits one
  (unknown surface exits 2). New `idc02-web-srv` surface writes the ansible
  payload directly; its preamble is derived from the canonical one with only
  the `:8080` site head changed (`http://127.0.0.1:8080` + `bind 127.0.0.1`,
  matching the web quadlet's `127.0.0.1:8099:80` publish). Route inclusion:
  no `edges:` or surface listed. Per-surface `extra` blocks carry edge-policy
  snippets that aren't registry routes. HLS_BLOCK re-indented (was one tab
  shallow).
- `docs/ssot/infrastructure/ssot.routes.yml`: new `idc02-web-srv` edge;
  `consumers.caddy_surfaces` documents emit→deploy per surface; `embed-nest`
  registered as a proxy route (was hand-only in stacks/web/Caddyfile);
  `board`/`board2` gained `headers:{Cache-Control: no-store}` (was hand-only);
  `authelia-pilot` gained `edges:[tony-dell-web]` (forward_auth → 127.0.0.1:9091
  is dell-local, dead on idc02); comment noting the yolo 410 tombstone is
  surface-extra, not a route.
- `ansible/files/idc02/web-srv/Caddyfile`: regenerated — deltas vs live are
  +`/health`, +`/apps/embed-nest*`, `no-store` on board routes, camwall widened
  `/apps/camwall/data*` → `/apps/camwall*` per registry, yt-cache/yt-corpus moved
  :80→:8080 (equivalent — :80 proxies to :8080 anyway). authelia-pilot and
  usage-feed correctly absent.
- `ansible/playbooks/caddy-converge.yml`: comment updated (file is now
  generated, not hand-synced).
- `stacks/web/public/apps/routes.json`: regenerated (embed-nest, idc02-web-srv
  edge, previously-uncommitted :8443 serve mount).
- `docs/ssot/jobs/infrastructure/2026-12-10-idc02-web-srv-caddyfile-emitter.yml`:
  job trail with deltas, verification, and follow-ups.

## Result

Commit `2cbd378ff50` on `dispatch/20261210-100855-ansible-files-idc02-web-srv-ca`
(6 files, +287/−50). Verified: `caddy validate` passes in podman for both emitted
files; path-set diff old-vs-new shows only intended route deltas; `render-routes.py
--check` → 55 routes, same 17 pre-existing shadow warnings; yaml.safe_load +
py_compile clean; pre-commit SSOT gates passed.

## How to verify / next step

- Repo-side: `python3 scripts/render-routes.py --check` and
  `python3 scripts/render-routes.py --caddy` — outputs are stable.
- Deploy is NOT done (per dispatch rules): run
  `scripts/ansible-run.sh playbooks/caddy-converge.yml --limit idc02` when ready —
  it copy→`caddy validate`→graceful-reloads `~/web-srv/caddy/Caddyfile`.
- Reviewer note: camwall widening and the new embed-nest/no-store//health
  additions are deliberate convergence to the registry — veto before converge
  if any is unwanted (details in the job doc).
- Known remaining drift (out of scope, noted in job doc): committed
  `stacks/web/Caddyfile` still lacks the registry's or-panel routes; nothing
  schedules render-routes.py regen (same as before — manual regen+commit).

lessons:
- Caddyfile site-opener patterns must anchor on newline — `:8080 {` also matches `reverse_proxy 127.0.0.1:8080 {` mid-line.
- podman run --rm -v file:ro caddy:latest caddy validate --adapter caddyfile validates Caddyfiles locally — no host install needed.
- When making a file honestly generated, diff old-vs-new by PATH SET (handle/handle_path args), not text — reordering/comment loss are expected, dropped routes are not.
- A registry route that check-routes.py fs-probes (kind:static) must have a real dir under stacks/web/public — tombstones/policy blocks belong in renderer surface extras, not routes[].
