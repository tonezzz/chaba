---
category: operations
---

> **Current access (2026-12-13)** — the `tony-omen.local`/`:3002`/`:9001`
> endpoints below are pre-split/pre-migration (the :3002 web UI is
> retired). MDDB is now tailnet quadlets with per-collection planes —
> memory `:11023` (`ada-ha-bank-*`), ops `:11025` (`ada-ha-*` telemetry,
> scenario-reports), logs `:11026` (`host-logs`, `device-telemetry`),
> content `:11027` (`kb-*`, `chaba-*`, `ada-cms-*`, `infrastructure-ssot`).
> REST base `http://<plane-host>:<port>/v1` — plane table in
> `docs/kb/mddb-ops-split.md`. The mddb MCP (`:9000`) fronts the memory
> plane only; content collections need REST on :11027 (MEM-2249).

# Web UI: Open browser and use search interface

# MCP Integration: Use via AI assistants

curl -X POST http://100.102.134.91:11027/v1/vector-search \
-H "Content-Type: application/json" \
-d '{"query":"mcp infrastructure configuration","limit":5,"collection":"infrastructure-ssot"}'

````

## MDDB Search Usage

### Web Interface

**Access**: http://tony-omen.local:3002/

**Features**:
- Collection filtering
- Semantic search with relevance ranking
- Document preview and full content view
- Metadata display (source, collection, timestamps)

**Best For**:
- Browsing documentation structure
- Exploring related content
- Visual search interface
- Quick lookups

### MCP Integration

**Server**: mddb MCP `:9000` — fronts the memory plane (:11023) only; content collections (`kb-*`, `chaba-*`, `ada-cms-*`) are NOT reachable via MCP, use REST :11027 (MEM-2249)

**Tools Available**:
- `vector_search`: Semantic search across collections
- `get_document`: Retrieve full document content
- `list_collections`: List all available collections
- `vector_stats`: Get search subsystem statistics

**Usage Examples**:
```javascript
// Semantic search
mcp_call_tool("mddb", "vector_search", {
  "query": "GPU memory management",
  "limit": 5,
  "collection": "kb-features"
})

// Get specific document
mcp_call_tool("mddb", "get_document", {
  "key": "infrastructure-ssot.health",
  "collection": "ssot-infrastructure"
})

// List collections
mcp_call_tool("mddb", "list_collections", {})
````

**Best For**:

- AI assistant queries
- Programmatic access
- Integration with workflows
- Automated searches

### REST API

**Endpoint**: plane-aware — `http://<plane-host>:<port>/v1`; memory/content examples below use :11023/:11027 respectively (see banner)

**Key Endpoints**:

- `/health`: System health check
- `/v1/stats`: Database statistics
- `/v1/vector-stats`: Search subsystem statistics
- `/v1/vector-search`: Semantic search
- `/v1/vector-reindex`: Reindex collections
- `/v1/search`: Filter/list only — **ignores `query`** (no keyword or
  relevance matching; use `filterMeta`/`filter` to narrow, or
  `/v1/vector-search` for query relevance). Single-doc fetch is
  `POST /v1/get {collection,key,lang}`.

**Usage Examples**:

```bash

```
