# redis (tony-dell)

Loopback-only Redis 7.4 cache. Migrated from hand `podman run` to
quadlet management 2026-12-06 (card OPS-1935) — census flagged it
UNMANAGED with RestartPolicy=no.

## Switchover (pending approval — brief restart)

    podman stop redis && podman rm redis
    systemctl --user daemon-reload
    systemctl --user start redis.service

Data: old anonymous volume was empty at migration; `redis-data` named
volume starts fresh. No consumer impact expected (cache).
