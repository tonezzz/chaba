# NestTools gateway eval — decision doc

Card: `nesttools-gateway-eval` (ref OPS-2004, source AUD-1944 external scan).
Date: 2026-12-07 · Evaluated by: devin dispatch (timeboxed).
Doctrine: `docs/kb/agent-tool-federation.md` — registry declares, services
enforce; `docs/kb/lane-identity-contract.md` — lane identity is
lane-semantic, not transport-derivable.

## Question

OPS-1891 (`nesttools-phase3-generators`) landed 2026-12-06: `scripts/
gen-tool-surfaces.py` emits per-lane surface configs from
`ssot.tools.yml` (ada-voice manifest rows + decl stubs, ada-ocb
opencode.json mcp block + ada-control tool list, devin
`mcpServers.<host>.json` + wrapper bindings) with a `--check` drift
gate. Card `nesttools-gateway-eval` asks: instead of N generated
per-lane configs, could **one NestTools gateway endpoint serve all
lanes**? Candidates: IBM/mcp-context-forge, agentic-community/
mcp-gateway-registry, docker/mcp-gateway. Constraints: self-hosted,
tailnet-only, no SaaS, must preserve per-lane policy gates.

Card note (binding): *"Do NOT adopt before OPS-1891 proves generation
works — gateway solves distribution, not catalog truth."* OPS-1891 is
now proven (phase-3 job `2026-12-06-nesttools-phase3-generators.yml`,
0 drift failures on both hosts); this eval is the phase-4-adjacent
question it deferred.

## Verdict: SKIP — keep generation; no candidate adopted

A single gateway endpoint **cannot serve all lanes** for structural
reasons, and for the two MCP-native lanes where it could theoretically
collapse N server entries into 1 endpoint, it buys a lateral move that
adds an always-on service, a second policy plane, and a SPOF — while
covering none of chaba's actual per-lane gates.

### Why "one endpoint for all lanes" fails structurally

1. **Lanes are heterogeneous transports.** ada-voice is a realtime
   voice API: its tools are native function declarations executed
   in-process by `tool_runner` mixins inside `realtime_provider.py`.
   Gemini Live needs the declarations in the model's tool list — an
   MCP endpoint cannot inject them, and routing calls through a
   gateway would mean rewriting ada-voice's entire tool dispatch while
   *losing* lane-side gates (`confirmed=true`/`_CONFIRM_RE`, `cfm-*`
   confirm tokens, `SECONDARY_BLOCKED_TOOLS`, `acl_decision()`
   speaker tiers). ada-ocb is a FastMCP stdio bridge; devin lanes are
   MCP clients reading `mcp_config.json`; devnest artifact-only
   executors (`kk_mac_local`, `nlm_batch`) have no tool surface at
   all — there is nothing for a gateway to serve them.
2. **Per-lane policy is lane-semantic, not transport-ACL.** The real
   gates are voiceprint speaker tiers (owner/secondary/unrecognized,
   fail-open posture), `selection_token`/`confirmed` two-call gates,
   `CHABA_ALLOW` guest allowlist + control_entity deny-patterns,
   per-host devin `mcp-allowlist.py` filters, and the lane-asserted
   actor envelope proposed in `lane-identity-contract.md`. A gateway
   sees only transport identity + a bearer token. Enforcing these
   gateway-side means duplicating policy semantics in a second system
   — precisely the hand-maintained parallel registry NestTools exists
   to eliminate.
3. **Doctrine conflict.** "Registry declares, it does not enforce";
   board-api stays the single write door. A gateway adds a third
   enforcement layer between lanes and doors that cannot evaluate the
   gates that matter, so it would be a *weaker, drift-prone copy* of
   policy, not enforcement.
4. **Distribution is already solved.** `gen-tool-surfaces.py --check`
   diffs generated output against every live surface (ada-voice
   manifest/decls, opencode.json, ada_mcp.py, devin mcp_config per
   host, wrappers + ansible pool) — the "one endpoint" benefit
   (fewer config files to keep in sync) is already captured by
   generation + drift CI, without an always-on hop.

### Candidate evaluation

| candidate | stars | self-host | per-lane tool gating | fit |
|---|---|---|---|---|
| IBM/mcp-context-forge | ~4.9k | yes — PyPI `mcp-contextforge-gateway`, FastAPI + SQLite default (PG/Redis optional), Apache-2.0 | partial — token scoping + RBAC exist, but effective per-tool grants are **not yet enforced** (see below) | only viable future spike |
| agentic-community/mcp-gateway-registry | ~1.1k | yes but heavy — DocumentDB/Mongo scope store, separate auth_server + frontend, Cognito/Entra/Keycloak-oriented OIDC, Terraform/Helm ECS docs | yes — FGAC scopes control server/method/tool per group; virtual servers need grants on virtual + each backing server | right shape, wrong weight |
| docker/mcp-gateway | n/a (Docker MCP Toolkit plugin) | containerized, but designed around Docker Desktop / `docker-mcp` CLI plugin lifecycle | thin — profiles group servers; no per-lane policy model | wrong layer entirely |

**IBM/mcp-context-forge** — the strongest candidate on paper:
PyPI-installable, single binary-ish (`uvx`/`mcpgateway`), SQLite by
default, bearer tokens + JWT teams scoping + RBAC, OTel tracing, MCP
native (streamable-HTTP/SSE/WS/stdio), can wrap stdio servers as HTTP.
Disqualifier for *this* use: the feature a per-lane gateway needs —
effective per-tool authorization enforced dataplane-side — has open,
self-acknowledged gaps: issue #4647 ("Publish and enforce effective
tool authorization grants" — `tools/list`/`tools/call` do not enforce
the published allowlist; "valid JWT plus published virtual host" is
the current effective policy) and issue #3422 (scoped token
`permissions` not enforced per-method on `/rpc` + streamable-HTTP
`/mcp`). 1,061 open issues on a fast-moving codebase. Deploying it
today would put an enforcement plane with known holes in front of the
fleet's tool surface.

**agentic-community/mcp-gateway-registry** — conceptually the closest
model to "one endpoint, per-lane views": virtual MCP servers
aggregate backends behind one endpoint, FGAC scopes grant
server/method/tool access per IdP group, the fail-closed registration
gate admission-controls new servers. Rejected on weight and aim: it
is an enterprise registry (MongoDB/DocumentDB, dedicated auth server,
web frontend, OAuth2/OIDC against Cognito/Entra/Okta-class IdPs,
Terraform/Helm deployment guides). Its admission gate governs
*registration of assets*, not per-call lane semantics; standing it up
for four lanes on a tailnet is disproportionate, and its scope model
still could not express voiceprint tiers or confirm-token flows.
(Note: the card's "4.9k stars" figure belongs to ContextForge; this
repo is ~1.1k stars.)

**docker/mcp-gateway** — Docker's MCP Toolkit CLI plugin. It manages
MCP server *lifecycle* (run catalog servers as containers, inject
secrets, OAuth flows) and groups them into profiles — it is a
server-runner/catalog, not a per-lane policy distribution layer.
Also a naming hazard: `hwdsl2/mcp-gateway` ("UplinkCrate") is a
*different*, unrelated self-hosted MCP gateway — do not conflate.
Fleet hosts run podman quadlets, not Docker Desktop; wrong layer,
wrong policy model. Reject.

## What a gateway would actually replace — and why it isn't worth it

The only lanes where "one endpoint" is even expressible are the
MCP-native ones: devin's `mcp_config.json` (~17–23 `mcpServers`
entries/host) and ada-ocb's `opencode.json` mcp block + ada-control
bridge. There a gateway could collapse N client configs into 1
endpoint + N gateway-side registrations. But:

- Those configs are *already generated* from `ssot.tools.yml` with
  per-host scoping and `<PRIVATE_*>` secret placeholders — the
  config-line savings are marginal.
- Per-host allowlists (`mcp-allowlist.py`) and the ada-control bridge's
  selection/confirmed gates would still have to exist client-side or
  be re-implemented gateway-side — same duplication problem.
- New always-on SPOF on the tool path for every MCP-native lane,
  plus secrets now transit/are held by a third service.

ada-voice — the lane with the *strictest* policy surface — cannot
consume a gateway at all, so "one endpoint serves all lanes" is false
on its face.

## Revisit triggers (when this eval should be re-run)

- Lane count grows well beyond the current ~5 tool surfaces, or a new
  MCP-native lane needs dynamic tool federation that generation
  cannot express (e.g. runtime tool discovery across federated
  peers).
- ContextForge issue #4647 (effective per-tool grants) and #3422
  (per-method scope enforcement on MCP transports) are closed —
  re-check before any spike.
- If revisited: spike **ContextForge only**, bound to tailnet
  (`100.64.0.0/10`), SQLite backend, one bearer token per lane mapped
  to virtual hosts; keep board-api as the write door; treat gateway
  scoping strictly as a *distribution filter* — lane gates stay
  lane-side, doors stay service-side. mcp-gateway-registry stays
  rejected unless the fleet outgrows a single-host SQLite deployment.

## Sources

- https://github.com/IBM/mcp-context-forge (4,950★, Apache-2.0;
  `mcp-contextforge-gateway` on PyPI)
- https://github.com/IBM/mcp-context-forge/issues/4647 (open —
  effective tool grants not enforced dataplane-side)
- https://github.com/IBM/mcp-context-forge/issues/3422 (open — scoped
  token permissions bypassed per-method on /rpc + /mcp)
- https://github.com/IBM/mcp-context-forge/blob/main/docs/docs/manage/rbac.md
- https://github.com/agentic-community/mcp-gateway-registry (~1.1k★,
  Apache-2.0; virtual servers, FGAC scopes,
  fail-closed registration gate)
- https://github.com/agentic-community/mcp-gateway-registry/blob/main/docs/scopes.md
- https://github.com/docker/mcp-gateway (Docker MCP Toolkit plugin)
- https://github.com/hwdsl2/docker-mcp-gateway (unrelated "UplinkCrate"
  project — name collision noted)
- Internal: `docs/kb/agent-tool-federation.md`,
  `docs/kb/lane-identity-contract.md`,
  `docs/ssot/jobs/mcp-tools/2026-12-06-nesttools-phase3-generators.yml`,
  `docs/ssot/infrastructure/ssot.tools.yml`
