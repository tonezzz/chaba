---
category: infrastructure
status: verified
created: 2026-12-03
source: auto-kb
---

# OpenCode Model Grouping & Tiered Routing via Ansible

## Model Grouping Strategy
Instead of listing individual raw free model IDs (which churn frequently and bloat configs), group them logically into functional tiers matching the SSOT model-routing architecture (`docs/ssot/infrastructure/ssot.model-routing.yml`):
- **`l1c-free-auto`**: `openrouter/free` (Dynamic OR auto-router for zero-cost, high-resilience burst work)
- **`l2-flash`**: `google/gemini-2.5-flash` or similar low-latency fast models for standard steps
- **`t3-deep-moats`**: Premium high-context or reasoning models (e.g. Gemini 3 / Pro / Ultra)

## Ansible Integration
Managed via `ansible/playbooks/apply_opencode_config.yml` which deploys a clean template to `~/.config/opencode/opencode.json` (or project root).
