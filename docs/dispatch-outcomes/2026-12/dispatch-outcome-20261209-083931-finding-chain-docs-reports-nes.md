# Dispatch outcome — nesttools-ha-write-proxy-door-board-api-619318

## What was done

Produced the decision-ready design the card asked for and recorded it at
`docs/ssot/jobs/mcp-tools/2026-12-09-nesttools-ha-write-proxy-door-design.yml`
(committed on `dispatch/2026-12-09-083931-...`, 1 file, +573 lines). No
implementation — per the card, that is a follow-on once the identity
contract lands.

## Answers to the four design questions

1. **Read path — FULL proxy, not writes-only.** HA long-lived tokens
   cannot be read-scoped (no per-entity/service/method ACL; only
   endpoint-level admin gating). A lane keeping any HA token keeps full
   actuation capability, so a writes-only door is bypassable — "partial
   custody" is actually zero custody for the actuation threat. The door
   holds the only agent-lane HA credentials; reads are served from a
   per-instance state cache (5s poll, stale-while-error) so voice
   latency does not regress — idc03 lanes get *faster* reads (loopback
   cache vs today's tailnet HTTPS to tony-omen:8123).
2. **Gate — build now, don't wait for signed actor.** Per-lane door keys
   (random 256-bit, in the same per-lane env stores that hold HA tokens
   today) are a *verifiable* credential — real lane-level policy
   immediately: guest deny-patterns, devin per-instance scopes, rate
   limits, per-lane audit, instant revocation without touching HA.
   Asserted `actor` envelope flows for audit from day one; the signed
   actor later slots into a verifier registry for per-entity/per-speaker
   enforcement without re-architecture.
3. **Instances — tony-ha + mn-ha-dev in v1; michael-ha excluded.**
   michael-ha is third-party prod: pulling a door token there needs the
   pending Phase-B svc-user approval + the restricted-allowlist card.
   ada-ai-kraut :8003 keeps its owner LLAT (documented residual — the
   worst current custody hole).
4. **Guest lane — map to door policy.** Guest gets its own door key;
   the door enforces domain allowlist + entity deny-patterns
   (`lock|cover|button|gate|garage|door|siren|alarm`) server-side on
   entity_id AND service domain — strictly stronger than today's
   lane-code-only deny-patterns. Non-HA CHABA_ALLOW tools stay
   lane-side.

## Door shape (recommended)

Dedicated `ha-door.service` on idc03 (loopback + tailnet front), NOT
inside board-api — board-api's flock+git-commit mutation lifecycle
must not gate voice reads, and the door needs a background state-cache
poller. API: `GET /ha/<instance>/states`, `POST /ha/<instance>/call`
{op: get_state|service|history|camera}, Bearer door-key auth, JSONL
audit + denied-call ops events. Credential: new `svc-ha-door` non-admin
HA user via proven `scripts/ada/ha-svc-user.py`; needed endpoints
(GET /api/states*, POST /api/services/*) verified non-admin-safe.

## Migration order

Phase 0 build+observe → Phase 1 ada-ha-tony :8002 env flip (moves
control_entity + reads + tv_action together; soak then revoke svc-ada
LLAT) → Phase 2 chaba-guest + standby/lab creds → Phase 3
speaker.enroll HA leg (voiceprint store stays lane-local by design) →
Phase 4 devin via `ha-door-mcp` stdio shim (michael-ha stays
restricted-allowlist) → Phase 5 signed-actor activation → Phase 6
hygiene cards (michael-ha, infra consumers, owner-LLAT residue).

## Side finding — carded

ha_mcp_tools `private_*` URL secrets are **committed live in SSOT**
(`ssot.services.yml`, `ssot.home-assistant.mcp.yml`) while
gen-tool-surfaces redacts them as `<PRIVATE_TOKEN>` — full HA control
credentials in git. Filed `nesttools-security-rotate-scrub-ha-mcp-p-223447`
(rotate 3 MCP secrets + repoint consumers + scrub SSOT).

## How to verify

- `python3 -c "import yaml; yaml.safe_load(open('docs/ssot/jobs/mcp-tools/2026-12-09-nesttools-ha-write-proxy-door-design.yml'))"` — parses.
- Card comms on `nesttools-ha-write-proxy-door-board-api-619318` carry the progress + outcome notes; new card `nesttools-security-rotate-scrub-ha-mcp-p-223447` is in backlog.
- `git show e4fa5303f9b` on the dispatch branch.

## Notes / caveats

- One contradiction flagged in the doc: a job doc claims non-admin svc
  users get 401 on all service calls, but svc-ada does control_entity
  daily on a non-admin LLAT and HA docs don't admin-gate
  POST /api/services — implementation must verify the door user's exact
  endpoint matrix (noted under token_custody + findings).
- Open questions listed in the doc for Tony (michael-ha timing, cache
  staleness default, door-in-board-api override option, history/logbook
  admin-gating).

lessons:
- HA LLATs cannot be read-scoped — any token on a lane = full actuation, so "writes-only proxy + retained read tokens" is zero custody, not partial. Full proxy or nothing.
- All live ada voice backends co-locate on idc03 loopback — a door on idc03 adds ~zero latency for tony lanes and the state cache makes reads faster than today's tailnet REST.
- ha_mcp_tools private_* URL secrets are committed verbatim in ssot.services.yml + ssot.home-assistant.mcp.yml even though gen-tool-surfaces redacts them — SSOT source files can carry live credentials; grep for `private_` when auditing secrets posture.
- board-api is the wrong host process for a latency-sensitive read proxy: its flock+git-commit write lifecycle would gate voice reads — dedicated service is the right shape.
