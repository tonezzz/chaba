# yomi-api (idc03)

Yomi LINE-integration API (`node scripts/yomi/yomi-api.mjs` from the
served chaba checkout), loopback :3000. Migrated from hand
`podman run` to quadlet 2026-12-06 (card OPS-1935).

Env: `~/.config/secrets/yomi-api.env` (0600) — 19 vars extracted
verbatim (GEMINI_API_KEY, POSTGRES_PASSWORD + lane config); secrets
slot declared tracked-only pending vault backing (SEC-1936).

NOTE: mounts the served checkout `chaba-tony-dell` — the API serves
code straight from it, so repo syncs affect the running service.

## Switchover (pending approval — brief restart)

    podman stop yomi-api && podman rm yomi-api
    systemctl --user daemon-reload
    systemctl --user start yomi-api.service
