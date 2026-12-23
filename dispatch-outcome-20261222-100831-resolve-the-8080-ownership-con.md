# Dispatch outcome — tony-dell :8080 ownership conflict (card tony-dell-caddy-8080-vs-tailscale-serve-race)

## Decision: option (a) — restore the documented owner split

`ssot.mysystem.home.yml` always declared the intended design: **tailscaled
owns `100.68.142.13:8080` (https via `tailscale-serve-8080.service`) and the
web caddy serves `http://127.0.0.1:8080` only (`bind 127.0.0.1`)**. The
deployed `stacks/web/Caddyfile` had drifted to a wildcard `:8080 {` site
head — the file's own git history shows it was originally emitted as
`http://127.0.0.1:8080 { bind 127.0.0.1`. The wildcard is what raced the
serve unit for the tailnet IP at boot.

Option (b) was rejected: the reboot runbook's `caddy-tailnet` post-check
probes `https://tony-dell.taila0626a.ts.net:8080/apps/tony-live/` (a
declared consumer), and `ssot.security.tony-dell.yml` /
`ssot.audit.baseline.yml` declare the unit+mount as intended infra.

## Consumer audit (option-b gate)

Searched dashboard JSONs (`docs/home-assistant/dashboards/`), deployed
`www/*.js`/`stacks/web/public`, all Caddyfiles, tool surfaces, and card
comms for `https://tony-dell.taila0626a.ts.net:8080`:

- ada-ha chaba-admin node-red iframe — fixed to idc02 on 2026-11-08
  (dispatch outcome `20261108-131559`).
- `IMAGEN_URL http://tony-dell...:8080/apps/imagen2/api` in generated
  mcpServers JSONs — dead consumer: imagen routes archived 2026-10-07,
  endpoint 404s even before this change; uses plain http anyway.
- `http://tony-dell:8080` LAN/tailnet plain-http refs — the only live
  plain-http surface was the accidental wildcard; it is now intentionally
  unserved (tailnet https :8080 is the contract). No declared consumer.
- Live probes after fix: `https :8080/health`, `https :8080/apps/tony-live/`,
  `https :443/health`, `http :80` (loopback + LAN `192.168.2.67`) all 200.

## Changes (commit 046fda22b6a on dispatch branch)

- `stacks/web/Caddyfile` — site head `:8080 {` →
  `http://127.0.0.1:8080 { bind 127.0.0.1` (restores original rendered form).
- `scripts/render-routes.py` — `CADDY_PREAMBLE` same head; new surface
  **`tony-omen-web`** → `ansible/files/tony-omen/web/Caddyfile` keeps the
  wildcard `:8080` head (omen's `web` container is bridge-networked,
  publishes `127.0.0.1:8080→container-IP:8080`; a container-loopback bind
  would be unreachable through the published port, and no tailscale-serve
  owns omen :8080). `CADDY_IDC02_PREAMBLE` now shares the loopback head
  verbatim (its emitted file is byte-identical — no diff).
- `ansible/playbooks/caddy-converge.yml` — tony-omen `src` repointed from
  `stacks/web/Caddyfile` to `ansible/files/tony-omen/web/Caddyfile`.
- `scripts/ops/converge-check.py` — comment updated for the new payload.
- `docs/ssot/infrastructure/ssot.routes.yml` — `tony-dell-web` edge note +
  new `tony-omen-web` edge declare the split; `tony-dell-serve` comment
  records that :8080 is a **foreground** serve unit invisible to
  `tailscale serve status`, so it is deliberately not a `mounts:` entry
  (check-serve-config compares declared upstreams against serve-status
  JSON and would false-positive forever).
- `docs/ssot/infrastructure/ssot.security.tony-dell.yml` — :8080 mount note
  marks tailscale-serve as sole owner of tailnet-IP:8080.

## Live state on tony-dell (verified)

- Mirror `chaba-tony-dell/stacks/web/Caddyfile` patched identically +
  `podman exec web caddy reload` — clean adapt.
- `tailscale-serve-8080.service` started via ansible ad-hoc
  (`systemd state=started enabled=true`): **active + enabled**.
- `ss -tln`: caddy `127.0.0.1:8080` + `*:80`; tailscaled
  `100.68.142.13%tailscale0:8080` — disjoint, EADDRINUSE impossible in
  either boot order.
- `podman restart web` cold-start: binds cleanly alongside tailscaled,
  all probes 200 (this approximates the boot race — the two sockets can
  never collide now).
- omen emitted Caddyfile `caddy validate` → "Valid configuration" inside
  the live `web` container.

## Caveats / follow-ups

- tony-dell's `chaba-tony-dell` mirror re-syncs hourly from origin; the
  live Caddyfile edit converges permanently once this branch merges. Until
  then the running caddy config is already correct (caddy doesn't watch
  the file); a container restart inside the gap could briefly reload the
  old wildcard — self-heals on merge.
- Plain `http://<tailnet-IP>:8080` and `http://<LAN-IP>:8080` are no longer
  served on tony-dell (previously wildcard-accidental). If a consumer
  surfaces, add `tailscale serve --http=8080` to the unit or re-declare.
- Post-reboot verification per done-when: structurally guaranteed (disjoint
  binds), but a real reboot check is still worth doing at the next window —
  `ss -tln | grep 8080` should show caddy on 127.0.0.1 only.

spec_coverage:
  - item: "Resolve :8080 ownership permanently — declare one owner in SSOT"
    status: done
    note: "ssot.security.tony-dell.yml :8080 mount + ssot.routes.yml edge notes; tailscale-serve-8080.service owns tailnet-IP:8080, caddy loopback-only"
  - item: "unit state matches declaration"
    status: done
    note: "tailscale-serve-8080.service active+enabled on tony-dell (verified systemctl)"
  - item: "post-reboot verify shows no EADDRINUSE crash-loop"
    status: partial
    note: "podman restart web cold-start verified disjoint binds + all endpoints 200; a literal host reboot was not performed — structural guarantee holds regardless of boot order"
  - item: "verify consumer refs before choosing (dashboard JSONs, www/*.js, caddy configs)"
    status: done
    note: "audit in outcome doc — no live https :8080 consumers; plain-http :8080 was wildcard-accidental"

lessons:
  - "Foreground `tailscale serve --https=PORT` units never appear in `tailscale serve status` — do NOT declare them as ssot.routes.yml mounts: entries or check-serve-config false-positives forever."
  - "stacks/web/Caddyfile is deployed to BOTH tony-dell (host-network podman) and tony-omen (bridge-networked docker): a bind that is correct on one breaks the other — per-surface preambles in render-routes.py are the mechanism."
  - "Bridge-networked docker publish 127.0.0.1:P->P forwards to the container IP, not container loopback — `bind 127.0.0.1` inside the container makes the published port unreachable."
  - "The committed stacks/web/Caddyfile drifts from render-routes.py output (hand edits); site-head changes must be made in BOTH the committed file and CADDY_PREAMBLE or the next render regresses them."
