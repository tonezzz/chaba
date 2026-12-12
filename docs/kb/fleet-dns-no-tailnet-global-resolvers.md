---
category: troubleshooting
status: verified
created: 2026-12-12
source: auto-kb
---

# Fleet DNS: tailnet has no global resolvers — every host needs local DNS

## What it is

`tailscale dns status` on every checked host (2026-12-12) reports
**"no resolvers configured, system default will be used"** — the tailnet
carries MagicDNS for `*.taila0626a.ts.net` names only and NO upstream
forwarder for public names. Each host must therefore keep working local
DNS (LAN router / DHCP / NM profile) independent of tailscale.

## Incident (tony-omen, ~2026-12-10 → 12-12)

- `eno1` NM profile is `ipv4.method=manual` with **empty `ipv4.dns`**;
  `wlo1` was down ("connecting (need authentication)").
- systemd-resolved ended up with only `tailscale0` in DNS scope →
  **total external DNS failure** while IP connectivity stayed fine
  (`curl https://1.1.1.1` → 301, `curl github.com` → resolve error).
- Impact: `chaba-backup.service` failed nightly since 12-10 (rclone
  `gdrive:` token refresh can't resolve `oauth2.googleapis.com`);
  7/22 mcp live-probe failures on tony_omen — all remote-API servers
  (github, context7, docs-trade, notebooklm, alphavantage, colab-mcp).

## Diagnosis pattern

- `getent hosts <external-name>` fails but curl by IP works → DNS-only
  outage, not connectivity.
- `resolvectl status` → look for links with `Current Scopes: none` and
  only `tailscale0` holding DNS scope.
- `nmcli -g ipv4.method,ipv4.dns con show <conn>` → manual profile with
  empty dns is the smoking gun.

## Fix

```
nmcli con mod eno1 ipv4.dns "192.168.2.1 1.1.1.1" && nmcli con up eno1
```

(needs sudo/polkit on the host). Card: OPS-2188. Also verify why `wlo1`
lost authentication around 2026-12-10 — possible network change.

## Prevention

- config-drift-audit / audit-hosts should assert every host has ≥1
  non-tailscale DNS server in `resolvectl status`.
- When a tailnet "works but nothing resolves", check local DNS scopes
  BEFORE touching tailscale — tailscale is usually the victim, not the
  cause.
