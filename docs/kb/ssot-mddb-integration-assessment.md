---
category: operations
---

# SSOT-MDDB Integration Assessment

> **Dated snapshot (2026-08-12)** — point-in-time assessment, not a
> current reference. Every `:11023`/`tony-dell` endpoint below predates
> the MDDB plane split; today :11023 is the memory plane only. Current
> map: `docs/kb/mddb-ops-split.md` (top section) — :11025 ops,
> :11026 logs, :11027 content/CMS, :11028 embed replica (RETIRED
> 2026-12-20, card mddb-embed-11028-retire-execution).

**Date**: 2026-08-12
**Purpose**: Assess options for using MDDB for SSOT search while keeping direct YAML editing

## Current State

**SSOT YAML Files**: Direct edit, traditional search (grep, ssot-search)
**MDDB KB Content**: Migrated KB articles, semantic search
**Integration**: None - separate systems with different purposes

## Assessment Criteria

1. **Search Quality**: Semantic search vs traditional pattern matching
2. **Edit Workflow**: Preserve direct YAML editing
3. **Consistency**: Keep YAML and MDDB in sync
4. **Maintenance**: Minimal overhead for sync mechanism
5. **Implementation**: Technical complexity and reliability

## Recommendation

### Option 1 (SSOT YAML → MDDB Sync) - Recommended

**Rationale**:
- Preserves direct YAML editing workflow
- Enables semantic search across SSOT
- Reasonable implementation complexity
- YAML remains source of truth
- Can implement incremental sync

**Implementation Plan**:
1. Create sync script for SSOT YAML → MDDB
2. Add SSOT-specific collections to MDDB
3. Implement manual sync command
4. Add file watcher for automated sync (optional)
5. Test search quality with YAML content

**Pilot Implementation**:
- Start with `docs/ssot/infrastructure/ssot.mcp.yml`
- Create `ssot-infrastructure` collection
- Test semantic search quality
- Evaluate sync mechanism reliability

### Alternative: Option 2 (SSOT Documentation in MDDB)

**Use Case**: If semantic search quality with YAML content is poor
- Create human-readable SSOT documentation in MDDB
- Link to YAML files for reference
- Maintain documentation separately from config
- Better search relevance, higher maintenance

## Technical Considerations

### YAML Content in MDDB
**Challenge**: YAML syntax may affect semantic search quality
**Solution**: Format as Markdown code blocks with descriptive headers
**Example**:
```markdown
# MCP Infrastructure Configuration

## Server: github
- Name: GitHub Integration
- Description: GitHub API integration
- Implementation: docker ghcr.io/github/github-mcp-server:latest

## YAML Content
```yaml
github:
  name: GitHub Integration
  description: GitHub API integration for workflow automation
  implementation: docker ghcr.io/github/github-mcp-server:latest
```
```

### Sync Mechanism
**Approach**: Manual sync command + optional file watcher
**Command**: `scripts/sync-ssot-to-mddb.py`
**Trigger**: Manual after SSOT changes, or automated via inotify
**Validation**: Check YAML syntax before sync

### Collection Structure
**Proposed Collections**:
- `ssot-infrastructure`: Infrastructure SSOT files
- `ssot-apps`: Application SSOT files
- `ssot-kb`: Knowledge base SSOT files
- `ssot-health`: Health check SSOT files

### Metadata Schema
```json
{
  "meta": {
    "title": "ssot/infrastructure/ssot.mcp.yml",
    "source": "ssot",
    "original_path": "ssot/infrastructure/ssot.mcp.yml",
    "type": "yaml",
    "collection": "ssot-infrastructure",
    "last_synced": "2026-08-12T16:00:00Z"
  }
}
```

## Next Steps

1. **Pilot Test**: Sync one SSOT file to MDDB, test search quality
2. **Evaluate Results**: Assess semantic search relevance with YAML content
3. **Decision**: Choose between Option 1 and Option 2 based on pilot
4. **Implementation**: Deploy chosen approach across all SSOT files
5. **Documentation**: Update SSOT maintenance procedures

## Related Documentation

- **MDDB Implementation**: docs/kb/mddb-implementation-complete.md
- **Multi-Project Implementation**: docs/kb/mddb-multi-project-implementation.md
- **SSOT Documentation**: docs/ssot/ssot.documentation-infrastructure.yml
- **SSOT Validation**: docs/ssot/ssot.validation-patterns.yml

## Implementation Status

**Status**: ✅ Completed (2026-08-12)

**Implemented**: Option 1 (SSOT YAML → MDDB Sync) with file watcher automation

**Components**:
- **Sync Script**: `scripts/sync-ssot-to-mddb.py` - Manual sync command
- **File Watcher**: `scripts/watch-ssot-sync.py` - Auto-sync on YAML changes
- **Systemd Service**: `scripts/ssot-sync.service` - Background service
- **Collections**: ssot-infrastructure (10), ssot-apps (15), ssot-general (15)

**Results**:
- **Files Synced**: 40/40 SSOT YAML files
- **Search Quality**: Excellent (0.54-0.72 relevance scores)
- **Response Time**: Fast (110-143ms)
- **Auto-Sync**: Functional with file watcher

## Health Monitoring Implementation (2026-08-12)

**Status**: ✅ Completed

**mcp-health Extension**: SSOT file watcher and MDDB monitoring integration

**Components**:
- **SSOT Health Config**: `docs/ssot/infrastructure/ssot.health.yml` - Updated with SSOT services
- **Systemd Service**: `ssot-sync.service` - Deployed to `/etc/systemd/system/`
- **Service Status**: Active and running (systemctl status ssot-sync.service)

**Health Checks Added**:
- **ssot-sync-watcher**: Systemd service monitoring for SSOT file watcher
- **mddb-api**: HTTP health endpoint (port 11023)
- **mddb-stats**: HTTP stats endpoint (port 11023/v1/stats)
- **mddb-vector-stats**: HTTP vector stats endpoint (port 11023/v1/vector-stats)
- **mddb-metrics**: HTTP metrics endpoint (port 11023/metrics)
- **mddb-container**: Container health check for MDDB service

**Service Configuration**:
- **Criticality**: ssot-sync-watcher marked as "important" service
- **Service Group**: ssot-sync group includes all SSOT and MDDB services
- **Dependencies**: ssot-sync-watcher → mddb-api dependency tracking
- **Recovery Actions**: Comprehensive recovery steps for each service

**Monitoring Results**:
- **SSOT Sync Watcher**: Active (systemd service running)
- **MDDB API**: Healthy (HTTP 200, 158ms response time)
- **MDDB Stats**: Healthy (HTTP 200, 153ms response time)
- **MDDB Vector Stats**: Healthy (HTTP 200, 148ms response time)
- **MDDB Metrics**: Healthy (HTTP 200, 158ms response time)
- **MDDB Container**: Running (docker container healthy)

**MCP Tools Integration**:
- **check_health**: Service-specific health checks
- **get_health_status**: Overall system health monitoring
- **analyze_dependencies**: Dependency analysis for ssot-sync-watcher
- **get_troubleshooting_info**: Enhanced troubleshooting for SSOT services

## Memory-System Reassessment (2026-09-18)

Full audit of the Devin memory layers on tony-dell and the drift found between them.

### Layer map

| Layer | Location | Role |
|---|---|---|
| Windsurf native memory | `~/.codeium/windsurf/` (memories/, user_settings.pb, cascade *.pb) | Built-in rules/auto-memories + trajectory store feeding session summaries |
| Rules | `.windsurfrules` → `ssot.windsurf.common.md` + overlays, `AGENTS.md`, `.windsurf/rules/` | Always-on behavior/context |
| Procedural | `.devin/skills/`, `.agents/skills/`, `.windsurf/workflows/` | How-to memory (auto-kb, ssot-search, deploys) |
| Project KB | `docs/kb/` (~312 md) | Curated operational knowledge |
| Personal KB | `~/devin-kb` → `~/CascadeProjects/devin-kb` (git-synced) | Cross-machine facts |
| SSOT + focus | `docs/ssot/*.yml`, `ssot.focus.*`, `focus-inbox/` | Structured truth + cross-session task state |
| MDDB | `http://tony-dell:11023` (~620 docs) | Semantic search index |

### Gaps found and fixes applied

- **Collection fragmentation**: `auto-kb.mjs` wrote to `chaba-*` collections while the bulk index used `kb-*`. Fixed `getMDDBCollection()` to emit canonical `kb-*`; `scripts/sync-kb-to-mddb.py` re-homes misfiled docs (`chaba-development`, `chaba-system`).
- **Stale sync paths**: `sync-ssot-to-mddb.py`, `watch-ssot-sync.py`, and `ssot-sync.service` pointed at removed `~/CascadeProjects/chaba*` paths. Repointed to `chaba-tony-dell`.
- **File↔MDDB drift**: ~200 of 312 KB files were not indexed; `sync-kb-to-mddb.py` backfills, detects drift via `content_md5` meta, supports `--missing-only`, `--sync-deletes`, `--dry-run`.
- **KB index generator bug**: `generate-docs.sh` used `head -1`, grabbing the `---` frontmatter line → index full of `[---]` entries. Now parses frontmatter and groups by real `category:`.
- **devin-kb path mismatch**: rule referenced `~/devin-kb`; repo lives at `~/CascadeProjects/devin-kb`. Rule updated (checks both), symlink created; repo archived on GitHub blocks push (unarchive to resume sync).
- **Empty native memory**: `~/.codeium/windsurf/memories/global_rules.md` populated with cross-project global rules.

### MDDB collection conventions (canonical)

- `kb-development`, `kb-features`, `kb-operations`, `kb-system` — `docs/kb/` files, keyed by filename, `source=kb`, category-mapped.
- `infrastructure-ssot` — all SSOT YAML.
- `chaba-architecture` — architecture docs (not KB files).
- `ada-ha-*` — Home Assistant event/snapshot captures.

## Change History

| Date | Change | Author |
|------|--------|--------|
| 2026-08-12 | Initial SSOT-MDDB integration assessment | devin |
| 2026-08-12 | Implementation completed - Option 1 with file watcher | devin |
| 2026-09-18 | Memory-system reassessment; kb-* canonicalization, sync-kb-to-mddb.py, path/index/global-rules fixes | devin |

## Tags

- ssot
- mddb
- integration
- yaml-sync
- semantic-search
- documentation-strategy
- hybrid-search

## See also

- [Ssot Mddb Option 1](ssot-mddb-option-1.md)
- [Ssot Mddb Option 2](ssot-mddb-option-2.md)
- [Ssot Mddb Option 3](ssot-mddb-option-3.md)
- [Ssot Mddb Option 4](ssot-mddb-option-4.md)
