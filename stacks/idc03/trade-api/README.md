# trade-api (idc03)

Trade project API (uvicorn `src.legacy_api:app`), loopback :9002.
Migrated from hand `podman run` to quadlet 2026-12-06 (card OPS-1935)
— census flagged UNMANAGED with RestartPolicy=no.

Env: `~/.config/secrets/trade-api.env` (0600) — 16 vars extracted
verbatim from the live container's env (API keys + DB creds); secrets
slot declared tracked-only in host_vars/idc03 pending vault backing
(SEC-1936).

## Switchover (pending approval — brief restart)

    podman stop trade-api && podman rm trade-api
    systemctl --user daemon-reload
    systemctl --user start trade-api.service
