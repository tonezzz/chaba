---
category: infrastructure
status: verified
created: 2026-12-03
source: auto-kb
---

# GhostRoute Watcher Integration & Ansible Management

## Summary
GhostRoute (`tonezzz/GhostRoute`) is integrated as the L1c OpenRouter free model rotator for OpenClaw. It automatically rotates OpenClaw's primary model across available OpenRouter `:free` models when throttled or encountering 404/rate limits, updating `~/.openclaw/openclaw.json` directly.

## Deployment & Configuration
- **Binary**: `~/.local/bin/ghostroute-watcher` (pipx editable install)
- **Service**: Systemd user service `ghostroute-watcher.service` on `tony_omen`
- **Ansible Playbook**: Managed via `ansible/playbooks/apply_ghostroute_watcher.yml` targeting the `pc` group.
- **Workflow**: Runs in daemon mode (`--daemon`), periodically polling OpenRouter models and updating OpenClaw config, requiring an OpenClaw gateway restart for changes to take effect.
