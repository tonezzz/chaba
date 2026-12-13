---
category: infrastructure
status: verified
created: 2026-12-03
source: auto-kb
---

# OpenCode Streamlined Configuration & Ansible Management

## Summary
OpenCode has been configured to use OpenRouter's dynamic free auto-router (`openrouter/free`) as its primary model, removing clutter from obsolete model lists.

## Deployment & Configuration
- **Config Path**: `~/.config/opencode/opencode.json` and project root `opencode.json`
- **Ansible Playbook**: `ansible/playbooks/apply_opencode_config.yml` targeting the `pc` group.
- **Model**: `openrouter/free` with `{env:OPENROUTER_API_KEY}`.
