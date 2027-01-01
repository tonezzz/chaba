# Dispatch outcome — service-name-indirection inventory

**Card:** `service-name-indirection` · **Date:** 2026-10-06 · **Mode:** inventory + plan, no mass edits (per spec)

## What was done

Scanned every `100.64.0.0/10` literal across:

- `~/.config` on tony-dell (all dirs: systemd, secrets, caddy, devin, containers, autostart, home-assistant, dnsmasq, yomi, …)
- fleet `~/.config` over SSH: tony-omen, idc01, idc02, mn01
- repo: `scripts/` (~65 files), `stacks/` (37), `systemd/` (15), `apps/`, `tony-dell/`, plus deployed copies in `~/.local/bin` (9) and `~/.config/caddy/public` (8)

**Not scanned:** idc03 (SSH key not installed — inventoried via `stacks/idc03/` sources), michael-ha (SSH denied; HAOS config isn't in `~/.config` anyway), kk-macbook (offline).

## Deliverable

`docs/ssot/jobs/infrastructure/2026-10-06-tailnet-ip-indirection-inventory.yml` — full per-file migration list with class tags:

- **class a — unit envs → MagicDNS names:** ~40 lines fleet-wide (log-shippers ×5 hosts, chaba-audit, websockify ×2, yomi/trade `--add-host postgre:`, barrierc, omen yomi-api/weaviate-embed-proxy, mn01 YOLO_FRAME_URL). The 2 gRPC `MDDB_REPLICATION_LEADER_ADDR` sites (dell + idc02 `mddb.container`) → leader MagicDNS name.
- **class b — HTTP clients → edge alias:** ~80 repo files (script `MDDB_URL`/`MDDB_BASE` defaults are env-overridable literals), `stacks/web/Caddyfile` (14 upstreams — the live edge file, mounted by web.service), HA `configuration.yaml` (2 omen URLs), `devin/mcp-scripts/run-playlive-macbook.sh`. **Prerequisite found:** `svc.internal` doesn't exist yet — needs Caddy vhost blocks + tailnet-wide resolution (extend the existing `~/.config/dnsmasq/postgre.conf` pattern).
- **class c — secrets envs → rendered from ssot.values.yml:** dell `~/.config/yomi/*.env` (7 keys), omen `secrets/idc02.env`, idc02 `secrets/ada-lab.env` (5 keys), mn01 `secrets/ada-ha-*.env`. Existing `${ssot(...)}` resolver (`scripts/mcp_debug/ssot.py`) is the render mechanism to extend.
- **keep-literal:** `PublishPort=`/`BIND_HOST=`/`--host`/dnsmasq `listen-address` binds need IPs at bind time → render-at-deploy or keep.
- **exempt:** docs (~125 files), backups, runtime state (`.storage/auth` `last_used_ip`, logs), retired idc01 tree.

## Stale/broken NOW (side findings — worth fixing regardless)

1. `~/.config/devin/mcp_config.json` → mddb MCP URL `http://100.74.146.0:9000/mcp` points at **retired idc01**
2. idc02: `jev-bench.service`, `ssot-optimization-snapshot.service`, `Caddyfile` ×2 → all still `100.74.146.0`
3. `stacks/services/ada-scenario-runner/` — all 4 units `MDDB_BASE_URL=http://100.74.146.0:11023/v1`
4. `stacks/web/Caddyfile` line 399 `reverse_proxy 100.74.146.0:3010` + line 345 LB still includes dead `idc01:8380`
5. `apps/obsidian/server.py` default → `100.74.146.0`
6. `~/.config/caddy/caddy-tony-dell.service` is **inactive** and its `--config` file is deleted — live edge is the podman `web.service` + a stale host `/etc/caddy/Caddyfile` (missing recent board-api block) behind a separate bare `caddy run` process — config drift worth resolving.

## Suggested phases (in the YAML)

0. Stand up `svc.internal` edge + resolution (prereq) → 1. fix stale idc01 refs → 2. class-a MagicDNS sed → 3. env-file renderer → 4. class-b alias cutover → 5. docs sweep optional.

**Verification:** `rg '100\.(6[4-9]|[7-9][0-9]|1[0-2][0-9])\.'` on the target set should shrink to `ssot.values.yml`, dnsmasq, bind literals, and exempt docs. Next host move should be: edit `ssot.values.yml` + one Caddyfile line, re-render, restart — no sed sweep.
