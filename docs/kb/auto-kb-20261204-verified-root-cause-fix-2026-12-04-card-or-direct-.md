---
category: troubleshooting
status: verified
created: 2026-12-04
source: auto-kb
---

# Verified root cause + fix (2026-12-04, card or-direct-bypass

## What it is

Verified root cause + fix (2026-12-04, card or-direct-bypass-leak-audit follow-up):

ada-ocb / OpenChamber sessions failing with "Opencode failed to send message with error: No cookie auth credentials found" means the session's model is pinned to opencode's BUILT-IN openrouter provider (providerID=openrouter, e.g

## Context/Background

Created 2026-12-04 from automated KB creation workflow.

Additional context: ada-ocb openrouter cookie-auth revert session 2026-12-04

## Key Details

### Technical Details
- **Generated**: 2026-12-04
- **Source**: Automated KB creation skill
- **Category**: troubleshooting

### Implementation
Verified root cause + fix (2026-12-04, card or-direct-bypass-leak-audit follow-up):

ada-ocb / OpenChamber sessions failing with "Opencode failed to send message with error: No cookie auth credentials found" means the session's model is pinned to opencode's BUILT-IN openrouter provider (providerID=openrouter, e.g. model openrouter/free or openrouter/<model>) and no OPENROUTER_API_KEY is in the opencode process env. That 401 body is OpenRouter's verbatim response to a missing Authorization header — it is NOT an OpenChamber/server auth problem.

Key facts:
- ocb panes (idc02 primary, tony-dell fallback) deliberately have NO direct OPENROUTER_API_KEY (AUD-0054 gateway-only policy; spend must land in LiteLLM SpendLogs). Do NOT fix this by re-adding the key — that was tried and reverted the same day.
- Correct fix: use litellm/or-* models (LiteLLM gateway http://100.102.134.91:4000, aliases in chaba stacks/idc03/litellm/config.yaml). Verified working: litellm/or-free-nemotron-ultra.
- Model pins live in TWO places: per-project opencode.json "model" key (e.g. ~/tony-projects/infra/opencode.json had "openrouter/free") and the session row's model column in ~/.local/share/opencode/opencode.db table session_v2 ({"id":...,"providerID":...}). Changing the project default does NOT update existing sessions — update session_v2.model too (sqlite3 UPDATE while service runs is fine; restart picks it up).
- opencode serve API doc endpoints are not exposed on the pane ports (both :4096 tailnet IP and managed :port serve the OpenChamber HTML UI); DB edit + service restart is the reliable path.
- Diagnose quickly: sqlite3 opencode.db "SELECT id,title,model FROM session_v2 WHERE model LIKE '%openrouter%'" — zero rows should remain.
- key-watch.py monitors only DECLARED slots (or-tony-omen, or-idc03 litellm.env); an ad-hoc key on an undeclared host/file is invisible to it — another reason direct keys are banned.

## Related Documentation

- **[auto-chaba-creation.md](../../.windsurf/workflows/auto-chaba-creation.md)** - Automated KB creation workflow

## Tags

- **auto-generated**: Automatically created KB entry
- **2026**: Year tag
