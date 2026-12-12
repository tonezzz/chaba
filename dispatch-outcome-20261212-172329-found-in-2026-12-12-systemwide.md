# Dispatch outcome — tony-omen-external-dns-outage-nm-eno1-pr-058aa4 (OPS-2188)

## Result: RESOLVED (verified) — fix was already applied on-host before this dispatch ran

The card's prescribed fix (`nmcli con mod eno1 ipv4.dns "192.168.2.1 1.1.1.1" && nmcli con up eno1`) had already been applied on tony-omen by uid=0 at 2026-12-12 11:41 (+07), confirmed via `journalctl -u NetworkManager` audit lines (`connection-update ... ipv4.dns`). This session verified every DONE-WHEN item that can be checked now and root-caused the residual MCP probe failures.

## Verified

- **DNS**: `nmcli -g ipv4.dns con show eno1` → `192.168.2.1,1.1.1.1` persisted; `getent hosts github.com` resolves; `resolvectl status` shows eno1 with DNS scope + DefaultRoute.
- **WiFi**: wlo1 / TP-Link_C4DC is active again (the "need authentication" state cleared).
- **Backup path**: `rclone lsd gdrive:` on tony-omen succeeds — the oauth2.googleapis.com token-refresh path is healthy. Last scheduled failure was 12-12 02:14, *before* the 11:41 fix; next scheduled proof is chaba-backup.timer at 12-13 02:00.
- **MCP probe re-run**: `python3 scripts/mcp-inventory.py --host tony_omen` → 18/22 ok (was 15/22 on 12-11). Recovered: github (50 tools), context7, docs-trade, alphavantage — all DNS-caused.

## Residual probe failures — NOT DNS, all root-caused

- **google-home-lan**: mn01 `google-home-mcp.service` crash-looping — conmon 2.1.13 `k8s-file doesn't support --log-tag`, status=126, restart counter ~2500 → port 8004 down fleet-wide.
- **notebooklm**: same conmon crash-loop on mn01 `notebooklm-mcp.service`.
- **yomi**: `~/.yomi/mcpb/run.mjs` missing on tony-omen (broken local MCPB install).
- **colab-mcp**: persistent "no initialize response" (pre-existing, tracked by card `mcp-tony-omen-live-probe-fail`).

## Actions taken

- Filed **OPS-2205** `mn01-podman-conmon-k8s-file-logtag-crashloop` via board-api /card (high priority — kills two fleet MCP lanes).
- Posted verification comms on the OPS-2188 card and root-cause comms on `mcp-tony-omen-live-probe-fail`.
- Job trail: `docs/ssot/jobs/ops/2026-12-12-tony-omen-dns-outage-verify.yml` (committed on dispatch branch `7f3f512fbe2`).
- Probe artifact: `reports/mcp-inventory/tony_omen-20261212T172403.yml` (gitignored L0).

## How to verify

- `ssh tony-omen 'getent hosts github.com'` → resolves.
- `ssh tony-omen 'journalctl -u chaba-backup.service --since "2026-12-13 02:00"'` after tonight's run → success.
- `python3 scripts/mcp-inventory.py --host tony_omen` → failing_expected should drop google-home-lan/notebooklm only after OPS-2205 lands.

lessons:
- A "no initialize response" MCP probe failure is not automatically DNS — colab-mcp/notebooklm/yomi failed identically before AND after the DNS fix; check the launcher chain (missing run.mjs, dead container, crash-looping service) first.
- mn01's google-home-mcp and notebooklm-mcp quadlets crash-loop on the conmon `k8s-file --log-tag` incompatibility (podman 5.7.0 vs conmon 2.1.13), restart counter ~2500 — silently kills two fleet MCP lanes regardless of client DNS.
- `rclone lsd <remote>:` is a fast end-to-end check for the exact chaba-backup failure class (OAuth refresh + DNS) — cheaper than waiting for the 02:00 timer.
- NM `connection-update` audit lines in `journalctl -u NetworkManager` (with uid=) are the fastest way to confirm who/when applied a live nmcli fix.
