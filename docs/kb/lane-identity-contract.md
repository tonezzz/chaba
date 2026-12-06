# Lane identity contract — who each agent lane is, and what doors can verify

**Status:** proposal (decision-ready). Feeds `gen-tool-surfaces.py`
(OPS-1891 / card `nesttools-phase3-generators`) and the phase-2 thin
adapter (OPS-1890). Evidence base: SEC-1901 write-door bypass audit
(`docs/reports/nesttools-write-door-audit-2026-12-06.md` §Identity
contract) + live code read of `scripts/board/board-api.py`,
`ssot.devnest-lanes.yml`, `ssot.tools.yml` `agent_lanes` vocab,
ada-pi speaker/session SSOT (`backups/ada-memory/infrastructure-ssot.json`).

**The one-sentence problem:** today every door sees only a transport
identity (tailnet login / `edge:<cf-email>` / `local` loopback) plus a
self-asserted `from` ∈ {devin, ada, chaba, tony}. A secondary voice
speaker, a guest, a dispatch runner, and Tony's own CLI session all
produce *identical* door calls. Generators that bake surfaces without a
contract will regenerate everything once identity lands.

## 1. Identity classes per lane (agent_lanes vocab + devnest executors)

| lane | identity class | lane-native principal it *could* assert | assertion mechanism today |
|---|---|---|---|
| `ada-voice` (ada-ha-tony :8002, ada-ha-michael :8003, PWA/relays) | **voice-person, tiered** | speaker person slug (`person.tony`, `person.kk`, …) + `owner` / `secondary` / `unrecognized` + voiceprint confidence + session id | SpeakerSession voiceprint → person binding (hysteresis, `NON_OWNER_MIN_CONF=0.70` for new foreign labels); `acl_decision()` over control_policies + device-grants + per-bank `allowed_tools`. **Fail-open: unrecognized voice keeps owner rights** (same posture as `SPEAKER_STALE_S` expiry; `_reverify_secondary_turn()` re-scores before denying). |
| `ada-voice-guest` (chaba-guest :8014, LAN :8126) | **allowlist-anonymous** | `guest` + enrolled `guest-<slug>` name after admin promotion | `CHABA_ALLOW` tool allowlist + `CHABA_DECLARATIONS` guest-scoped decls; `control_entity` deny-patterns `lock|cover|button|gate|garage|door|siren|alarm`; file-backed memory (no MDDB, no board tools). Bridge/QR tokens burn-once 15 min. Never reaches board-api today. |
| `ada-dev` (tony-omen :8005) | same as ada-voice | same | **Lane dead since 2026-11-27** (no listener; idc03 twin disabled OPS-1511). Same code path when alive — dev instance, no separate identity. |
| `ada-ocb` (opencode `ada_mcp.py` FastMCP "ada-control") | **session-scoped agent** | OpenCode `ses_*` session id + host + `active_card` per conversation | Ephemeral opencode session id (local sqlite); per-candidate `selection_token` + `selection_confirmation` (exact card ref) + `confirmed=true` two-call gates **inside the bridge**; native `question` menus. Nothing session-bound crosses to doors. |
| `devin` (CLI/Desktop + dispatch runners) | **machine+task context** | interactive: host + local Devin login (`~/.config/devin`); dispatch: runner host + `task_id` (`$TASK_DIR/tasks/<tid>`) + `claim.session` + branch `dispatch/<tid>` | Dispatch claim records `action.runner`/`action.task_id`/`claim.session` — all **self-asserted strings** at claim time; `do_finish` only checks the finish `host` equals the recorded runner name. Devin CLI auth is local-only; no fleet-verifiable session credential. |
| `antigravity` (agy 1.4.7, mn01 only) | **consumer account** | agy/Google account alias | Consumer Google login; **zero MCP servers, zero fleet identity, zero keys on fleet**. Eval-stage. |
| `devnest` (router plane — NOT a tool surface) | n/a — executors carry identity | — | Executors reuse the `devin`/`ada-ocb` surfaces above; see sub-lanes. |
| `future` | unprovisioned | — | Default = asserted-only → secondary ceiling until a lane key is provisioned. |

### Devnest executor sub-lanes (identity = claim context only)

| executor | class | writes | identity today |
|---|---|---|---|
| `kk_mac_local` | bounded read-only LLM (ssh+ollama on KK's Mac) | **artifact-only** — one JSON under `evals/kk-mac-lane/out/`\|`reports/`\|`docs/reports/`; admitted classes `summary`/`structured_extract`; no shell, no door calls | runner claim context (host + task_class) — **none — read-only-by-construction** |
| `nlm_batch` | NotebookLM Pro quota batch | **artifact-only** — result file in task dir; explicitly "NOT repo writes, NOT infra mutation" | `~/.notebooklm` profile on tony-omen + claim context — **none — artifact-only** |
| `paid_frontier` / `free_lane` | model lanes | inherit executor | runs THROUGH the devin or opencode executor — model choice is not an identity; inherits that executor's class |
| `deterministic` / `codemod` / `jev-routing` | script lanes | per-script contract | no LLM identity; deterministic transforms only |
| `local-gpu-packs` | Colab T4 workers | declared pack artifacts | egress-only worker + reverse-SSH tunnel; artifact contract |
| `manual` | Tony's hands | n/a | terminal — never dispatched |

## 2. What each door needs — the ACTUAL mechanism today

**board-api (the only fleet write door, idc03 :10000 / :8787):**

- POST gate = `caller_identity()`: `Tailscale-User-Login` (peer +
  every XFF hop inside tailnet/loopback nets), `edge:<cf-email>`
  (`X-Board-Edge-Key` constant-time + CF Access email), or `local`
  (loopback, no XFF). Anything else → 403.
- `from` body field: **self-asserted**. `actor()` restricts to
  ACTORS={devin,ada,chaba,tony}; REMOTE_WRITE_PATHS (`/lesson /job
  /report /publish /wiki/* /opencode-command /wp-comment`) use
  `job_actor()` which additionally accepts any daemon-looking name
  (`JOB_FROM_RE = ^[a-z0-9][a-z0-9._-]{0,40}$` — nearly unrestricted).
  `claim.host`/`finish.host` are likewise self-asserted; finish only
  requires consistency with the recorded runner string.
- GET reads: no per-request auth beyond tailnet reachability.
- Session delivery is one-way: board-api appends answers/comments into
  `$DISPATCH_DIR/tasks/<task_id>/answers.jsonl` on the runner host —
  the session never authenticates back.
- **No actor header, envelope, or signed token exists anywhere.** Any
  process that can reach the port (any tailnet node, any loopback
  service on idc03) can POST `from:"tony"` or claim `host:"tony-omen"`.

**Per-lane gate layers (all lane-side, none door-visible):**

| lane | gates that exist | what the door sees |
|---|---|---|
| ada-voice/ada-dev | `confirmed=true`+`_CONFIRM_RE` voice-affirm, `confirm_token` `cfm-*` single-use short-TTL, CONTROL_/MEMORY_/CALENDAR_/CMS_/DEVIN_CONFIRMED_/CAPTURE_CONFIRMED/DOC/DRIVE tool sets, `SECONDARY_BLOCKED_TOOLS`, manifest `policy`/`secondary_allowed`/`owner_only`, `acl_decision()` | `local`/tailnet login + `from:"ada"` |
| ada-voice-guest | CHABA_ALLOW decl allowlist + control_entity deny-patterns | n/a — no board tools in allowlist |
| ada-ocb | bridge-side `selection_token`/`selection_confirmation`/`confirmed` two-call + native menus | `local`/tailnet + self-asserted `from` (ada/chaba/devin vary by path; runner-agent even posts `from:"ada"` for answer receipts) |
| devin | mcp-allowlist.py per-host tool filters (github/yomi/postgres/playlive/kornia), Devin session permissions | `local`/tailnet + `from:"devin"` |
| devnest executors | claim-time class/executor/task_class pairing in `do_claim`, bounded artifact contracts | claim fields only |

## 3. Contract proposal — lane-asserted actor envelope

Every door-bound mutation MAY carry:

```json
"actor": {"lane": "ada-voice", "principal": "person.tony",
          "tier": "owner", "session": "<lane session id>",
          "auth": "signed", "asserted_at": "<iso8601>"}
```

- `lane` ∈ `agent_lanes` vocab + `service` + `human`.
- `principal` is lane-native: voice → person slug + tier + conf;
  guest → `guest[-slug]`; ocb → `ses_*` + host + active_card;
  devin/dispatch → runner host + task_id + session branch;
  agy → account alias; human → tailnet login / CF email; service → daemon.
- `auth` ∈ **`transport`** (verified tailnet/edge/local — today's
  floor), **`asserted`** (lane claims, unverified — audit +
  secondary-style narrowing ONLY, never grants `owner_only`),
  **`signed`** (HMAC/JWT with a per-lane key the door holds in
  `~/.config/secrets/` on idc03 — the only tier that can enforce
  policy server-side).
- Assertions are short-lived (≤10 min) to bound replay. Generators
  (OPS-1891) emit one `assert_identity()` helper per lane + a
  door-side verifier registry; phase-2 proxies forward the envelope
  unchanged. When `actor` is `signed`, doors derive `from`/attribution
  from `actor.lane`+`principal` instead of trusting the body field.
- `local` loopback callers should be REQUIRED to assert `actor` for
  policy-relevant fields — today any local process can POST as `tony`.

**Tier ceiling per lane (proposal):**

| ceiling | lanes |
|---|---|
| owner-tier (only via `signed` actor proving it) | `human` (transport-verified login IS the proof); `ada-voice`/`ada-dev` **only** when signed `tier=owner` on an owner-bound person/session |
| secondary-max | `ada-voice-guest` (by construction), secondary voice speakers, `ada-ocb`, `devin` (incl. dispatch), all devnest executors, `antigravity` |
| read-only-by-construction | `kk_mac_local`, `nlm_batch`, deterministic/codemod lanes — no door writes exist to gate |
| **cannot be asserted** | `antigravity` — consumer Google account, no fleet credential; treat as secondary/anonymous forever. Same default for any future lane until a key is provisioned. |

**Voice-lane caveat that must be decided, not assumed:** unrecognized
voice currently inherits owner rights (fail-open). If doors ever
enforce tiers, `tier=unrecognized` must map to *secondary*, not owner —
otherwise the envelope launders the fail-open posture into a signed
claim. Recommend: signed actor carries the real tier
(`owner|secondary|unrecognized`) and door policy treats
`unrecognized` as secondary for writes.

Until `signed` exists the honest statement stands: **doors enforce
transport + shape; lanes enforce tiers.**

## 4. Open questions (listed, not guessed)

1. **Scope of the envelope** — all POST paths, or REMOTE_WRITE_PATHS +
   card mutations first? (Proposal: all writes; reads stay open.)
2. **Key provisioning** — per-lane HMAC keys in `~/.config/secrets/`
   on idc03: who mints (ansible?), rotation cadence, compromise blast
   radius (a stolen lane key signs as that lane only — acceptable?).
3. **opencode session credential** — can an `ses_*` session carry a
   per-session or per-card claim token the bridge mints at start?
   `selection_token` is per-candidate-menu, not a session credential;
   the bridge would need the lane key (runner hosts ≠ idc03 — key must
   live per-host or the bridge proxies signing through a door-side
   mint endpoint).
4. **Does board-api already accept any actor header?** No — verified
   2026-12-06: only `Tailscale-User-Login`, `X-Board-Edge-Key` +
   `Cf-Access-Authenticated-User-Email`, loopback. `from`/claim `host`
   are body-asserted.
5. **`devin` lane granularity** — interactive Tony sessions vs dispatch
   sessions share `lane=devin`; distinguish via `principal`
   (task_id+branch vs interactive session)? Interactive Devin has no
   fleet-verifiable session id (sessions.db is local sqlite) — likely
   `asserted`-only, secondary-max for door writes unless Tony's
   tailnet login is the actor.
6. **Guest lane** — it has no board tools today; does it need a signing
   key at all, or is transport-only + allowlist sufficient until it
   gains door-bound writes?
7. **Unrecognized-voice policy** — keep fail-open owner rights for
   door writes, or tighten `unrecognized`→secondary (changes UX for
   first-time/unmatched speakers)?

## Links

- Registry/federation design: `docs/kb/agent-tool-federation.md`
- Enforcement-point evidence: `docs/reports/nesttools-write-door-audit-2026-12-06.md`
- Lanes: `docs/ssot/infrastructure/ssot.devnest-lanes.yml`
- Tool catalog: `docs/ssot/infrastructure/ssot.tools.yml` (`vocab.agent_lanes`)
- Door runbook: `docs/kb/board-api-write-door.md`
- Consumers: OPS-1890 (phase-2 thin adapter), OPS-1891 (phase-3 generators)
