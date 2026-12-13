# NestTools write-door bypass audit — 2026-12-06

Card: `nesttools-write-door-bypass-audit` (ref SEC-1901). Doctrine:
`docs/kb/agent-tool-federation.md` — *"policy enforcement stays at the
service layer — the registry declares, it does not enforce."*

Scope: every `ssot.tools.yml` row with `policy != read`
(`confirmed | owner_only | mixed`), traced to its real enforcement
point, verdict per row, bypasses carded or accepted-risked.

## Method / evidence

- Registry: `docs/ssot/infrastructure/ssot.tools.yml` (118 rows,
  parsed 2026-12-06).
- Door surface: `scripts/board/board-api.py` — `caller_identity()`
  (tailnet login / `edge:<cf-email>` / `local` loopback), `ACTORS`
  self-asserted `from`, `REMOTE_WRITE_PATHS`, per-endpoint validators.
- Lane gates: `docs/kb/ada-tools-commands.md` (generated catalog,
  ada-voice@c9a2f01) + `docs/kb/ada-tools-report.md` +
  `backups/ada-memory/infrastructure-ssot.json` (ada-voice SSOT docs:
  CALENDAR_WRITE_TOOLS/`_check_calendar_write_allowed`,
  confirm_token `cfm-*` 120s TTL, `_CONFIRM_RE` voice-affirm strip,
  `acl_decision()` resolver over control_policies + device-grants +
  bank `allowed_tools`).
- tools.d manifest tier: `integrations/ada-voice/backend/tools.d/
  manifest.*.yml` + module docstrings (e.g. `wp_update.py`:
  "Manifest policy=confirmed — the dispatch layer enforces
  confirmed=true/confirm_token before run() is reached").
- ada-ocb: `docs/ssot/infrastructure/ssot.tools.yml` notes +
  `stacks/idc02/ada-code/commands/ada.md` (selection_token /
  selection_confirmation / confirmed two-call contract). Phase-2
  thin-adapter (OPS-1890) is in-flight on a dispatch branch — verdicts
  below reflect master; the rewrite moves board *reads* server-side,
  mutations already target board-api.
- devin providers: `mcp-servers/*/server.py` tool surfaces +
  `docs/ssot/ssot.devin.tools.yml` + `mcp-tool-filtering` card
  (allowlist wrappers live on tony-dell).

## Two enforcement layers — read this first

There are TWO different things called "policy" and they live at
different layers:

1. **Write authentication/validation** — *who* may write and *what
   shape* it takes. This is what board-api doors enforce
   server-side: tailnet/edge/loopback identity, endpoint allowlists
   (wiki prefixes, extension names, job transitions, option actions),
   idempotency, flock serialization. Agents hold no WP/mddb creds.
2. **Tool policy tiers** — `confirmed`, `owner_only`, `secondary`.
   These are *lane* concepts (voice confirm, speaker owner-tier,
   selection tokens). **No door today can verify them**: board-api
   sees only the transport identity (a tailnet login or `local`) plus
   a self-asserted `from` ∈ {devin, ada, chaba, tony}. A secondary
   voice speaker and Tony's voice produce identical door calls; a
   dispatch runner and Tony's CLI session produce identical door
   calls.

So the verdicts below answer "does the mutation reach a service door
that authenticates + validates server-side?" A `door-enforced` row
still has its `confirmed`/`owner_only` tier enforced ONLY in the lane
— the door would accept the write from any tailnet identity. Closing
that second gap is the identity-contract problem (§Identity contract).

## Counts

53 non-read rows: **29 `kind: tool` + 24 `kind: provider`**.

Per lane (rows can serve multiple lanes):

| lane | non-read rows |
|---|---|
| ada-voice / ada-dev (shared surface) | 27 tool rows |
| ada-voice-guest | 3 (control_entity, memory.remember, speaker.enroll — shared rows) |
| ada-ocb | 5 (adobe_stock_qc, wiki.extensions shared + board.respond, board.card_action, mcp.ada_control) |
| devin | 24 provider rows |
| antigravity / devnest / future | 0 |

By policy: 6 `owner_only`, 22 `confirmed`, 24 `mixed` (all providers),
1 `confirmed` shared… (exact: owner_only = sys.track_device,
access.device_acl, access.member_keys, media.percussion = 4;
confirmed = 25 tool rows incl. shared; mixed = 24 providers).

## Verdict table — kind: tool (29 rows)

| canonical tool | surface name(s) | enforcement point | write destination | verdict |
|---|---|---|---|---|
| board.kanban* | `kanban` | board-api doors (/comment /action /request /card…) + in-module authority matrix | card YAML via door | **door-enforced** (registry says `read` — see drift §) |
| devnest.news | `devnest_news` | manifest `confirmed` (lane UX) → board-api (`/publish` news + wiki news doors) | WP news CPT / MediaWiki News | **door-enforced** |
| wiki.extensions | `wiki_extension`; ocb `ada_wiki_extension(s)` | manifest `confirmed` / ada_mcp two-call → board-api `/wiki/extension` | MediaWiki extensions | **door-enforced** |
| edu.lesson | `ada_lesson` | manifest `confirmed` → board-api `/lesson` | WP lesson CPT + mddb mirror | **door-enforced** |
| dev.opencode_dispatch | `ada_opencode_dispatch` | manifest `confirmed` → board-api (job/enqueue path) | nest_job queue | **door-enforced** |
| ops.sweep | `ada_sweep` | manifest `confirmed` → board-api (`/action` queue) | card actions | **door-enforced** |
| board.respond | ocb `ada_respond` | ada_mcp two-call `confirmed` → board-api `/respond` | card requests | **door-enforced** |
| board.card_action | ocb `ada_card_action` | ada_mcp two-call `confirmed` → board-api `/action` | card state | **door-enforced** |
| sys.track_device | `ada_track_device` | manifest `owner_only` + tool_runner identity | mddb:device-telemetry (+HA reads) | **lane-only** |
| access.device_acl | `ada_device_acl` | manifest `owner_only` | local `device-grants.json` | **lane-only → accepted-risk** (local-only) |
| media.adobe_stock_qc | `ada_adobe_stock`; ocb `ada_adobe_stock_qc(+_decide)` | manifest `confirmed` / ada_mcp two-call | picker-server :8777 → rclone/GDrive | **lane-only → accepted-risk** (single-purpose decision recorder) |
| access.member_keys | `ada_member_keys` | manifest `owner_only` | local member-key store + pwa `/i/<tok>` landing | **lane-only → accepted-risk** (local store; see note) |
| media.percussion | `percussion` | manifest `owner_only` | input-bridge (tony-dell) | **lane-only → accepted-risk** (reversible display actuation) |
| ha.control_entity | `control_entity` (+guest) | CONTROL_TOOLS + `_CONFIRM_RE` + confirm_token + ACL `control_allowed`/`acl_decision` | HA REST direct (token on backend) | **lane-only** |
| media.tv_action | `tv_action` | CONTROL_TOOLS + confirm | HA `rest_command.tv_action` | **lane-only** |
| media.cast_to_screen | `cast_to_screen` | CONTROL_TOOLS + CAPTURE_CONFIRMED + confirm | vcast displays | **lane-only** |
| media.cctv_wall | `cctv_wall` | CAPTURE_CONFIRMED + confirm | vcast + vms | **lane-only** |
| media.gev_command | `gev_command` | CONTROL_TOOLS + confirm | gev workspace | **lane-only** |
| media.camera_snapshot | `ada_camera_snapshot` | CAPTURE_CONFIRMED — gated ONLY when `screen=`/`target=` pushes to display; describe path open | vms read + vcast push | **lane-only** (conditional write) |
| memory.remember | `ada_remember` (+guest kind=guest) | MEMORY_WRITE_TOOLS + confirm_token + per-bank `allowed_tools` ACL | mddb banks direct | **lane-only** |
| memory.forget | `ada_forget` | MEMORY_WRITE_TOOLS + confirm_token | mddb banks direct | **lane-only** |
| agent.ops | `ada_ops` | MEMORY_WRITE_TOOLS seat + confirm | local ops/meta + mddb ops events | **lane-only → accepted-risk** (local-first; mddb ops writes noted) |
| speaker.enroll | `ada_enroll_speaker` (+guest who=guest) | confirm + secondary-block | local voiceprint store + HA person | **lane-only** |
| cal.write | `calendar_write` | CALENDAR_WRITE_TOOLS + confirm + `ADA_READ_ONLY` | Google Calendar (OAuth on backend) | **lane-only** |
| cal.tasks | `tasks` | CALENDAR_WRITE_TOOLS + confirm | Google Tasks | **lane-only** |
| cms.publish_page | `cms_publish_page` | CMS_WRITE_TOOLS + pending-confirm handshake | **wp-boards via `wp_client` + `wp-boards.env` ON the ada backend — NOT board-api** | **lane-only** |
| cms.edit | `cms_edit` | CMS_WRITE_TOOLS + pending-confirm handshake | wp-boards via `wp_client` direct | **lane-only** |
| dev.dispatch | `devin` | DEVIN_CONFIRMED_TOOLS + confirm | mddb `devin-handoff` ledger + dispatch spawn (systemd/tasks) | **lane-only** → corrected 2026-12-08 (see addendum: spawn leg door-enforced) |
| docs.archive | `docs` | DOC_TOOLS + DOC_CONFIRMED per-action, owner-tier | mddb documents bank + gdrive archive | **lane-only** |
| docs.drive | `drive` | DRIVE_TOOLS + DRIVE_CONFIRMED per-action, owner-tier | gdrive | **lane-only** |

\* `board.kanban` is declared `policy: read` yet its `comment|move|
queue|ask|file|draft|respond` actions mutate — safe because every write
terminates at a board-api door, but the registry label is wrong (see
registry-drift card).

## Verdict table — kind: provider (24 rows, all `policy: mixed`)

`mixed` delegates policy to "per-tool inside the server". Actual
enforcement = the MCP server's own tool surface + the devin lane's
`mcp-allowlist.py` wrapper filters (github≈22, yomi≈8, postgres≈6 —
implemented by card `mcp-tool-filtering`) + Devin session permissions.
**No service-layer policy door exists for any provider.** All are
**lane-only**; only mutating-capable ones are bypasses.

| provider | lane | mutating surface (verified/inferred) | verdict |
|---|---|---|---|
| mcp.github | devin | create_issue, add_issue_comment, create_pull_request, add_comment_to_pending_review, create_or_update_file, create_branch, pull_request_review_write (allowlisted ~22 of 48) | lane-only |
| mcp.gpu | devin | `hold_llama`/`resume_llama` (docker-compose GPU layer mutation), `generate_image` (job submit) | lane-only |
| mcp.llama | devin | chat/complete inference (GPU spend; no state write) | lane-only — accepted-risk (compute by design) |
| mcp.postgres | devin | allowlist ~6 incl. `execute` — **write-SQL capability unverified; if execute is unrestricted this is arbitrary DB mutation** | lane-only — VERIFY |
| mcp.yomi | devin | allowlist incl. **`send_message`** — real-world LINE sends | lane-only |
| mcp.playlive | devin | browser automation: navigate/click/fill/**eval**/upload/stash/**self_heal** (daemon restart)/reload_hosts | lane-only |
| mcp.debug | devin | mcp-debug → tony-dell diagnostic/exec surface | lane-only |
| mcp.alphavantage | devin | market data read | lane-only (read-only in practice) |
| mcp.docs_trade | devin | docs index read | lane-only (read-only) |
| mcp.context7 | devin | docs read | lane-only (read-only) |
| mcp.kornia | devin | allowlisted read-only eval tools (OPS-1055) | lane-only (read-only) |
| mcp.weaviate | devin | `search_kb`/`search_kb_status` only (verified server.py) | lane-only (read-only) |
| mcp.mddb | devin | MDDB MCP — doc add/update/delete across banks | lane-only |
| mcp.health | devin | health checks read | lane-only (read-only) |
| mcp.ha_home | devin | HA MCP — entity/service control | lane-only |
| mcp.ha_mn_ha_dev | devin | HA MCP (mn-ha-dev) | lane-only |
| mcp.ha_michael | devin | HA MCP (michael-ha) | lane-only |
| mcp.notebooklm | devin | notebook bridge — source/note mutation possible | lane-only — VERIFY |
| mcp.google_home | devin | DISABLED (oauth) | n/a |
| mcp.google_home_lan | devin | google-home-lan device control (cast/media) | lane-only |
| mcp.icloud | devin | AppleScript bridge — contacts/calendar/mail mutation | lane-only |
| mcp.colab_upstream | devin | Colab API — remote code execution (by design) | lane-only — accepted-risk (compute lane) |
| mcp.colab | devin | `colab_queue_start(confirm=)`, `colab_pack_submit` — has own confirm param | lane-only |
| mcp.ada_control | ada-ocb | the bridge itself; mutating tools = board.* rows above (door-enforced) | door-enforced via constituents |

## Bypasses — carded vs accepted-risk

### Carded (8 cards filed via board-api `/card`)

1. **`nesttools-door-wp-cms-writes`** (high) — the clearest leak.
   `cms.publish_page`/`cms.edit` write WP via `wp_client` +
   `wp-boards.env` held ON the ada backends — exactly the credential
   posture the unified door was built to eliminate. Same pattern in
   read-declared mutators: `wp_post`, `cpt_post`, `wp_chat_page`,
   `place_report`, `trip_calendar`, `kk_places(public=)`, the merged
   `wp` writer, `wp_update` (manifest `confirmed`). Fix direction:
   board-api `/cms` (or `/wp`) door owning wp creds; migrate writers;
   strip `wp-boards.env` from ada hosts.
2. **`nesttools-door-ha-actuation`** (medium) — `control_entity`
   (+guest allowlist), `tv_action`, `speaker.enroll` HA-person
   binding, devin `mcp.ha_home`/`ha_mn_ha_dev`/`ha_michael`,
   `mcp.google_home_lan`. Real-world actuation; only the in-lane
   `acl_decision` resolver + confirm gates stand in the way. Options:
   HA write-proxy door vs documented accepted-risk (resolver IS the
   boundary today) vs per-lane HA tokens (no per-entity policy).
3. **`nesttools-door-mddb-writes`** (medium) — `memory.remember`/
   `forget`, `asset_save`, `agent.ops` mddb events, `dev.dispatch`
   ledger, `docs.archive`, `conv_journal`, `sys.track_device`
   telemetry, devin `mcp.mddb`. Per-bank `allowed_tools` ACLs are
   in-lane only. Options: board-api `/memory` door vs mddb-side
   policy vs per-bank accepted-risk.
4. **`nesttools-door-display-vcast`** (low) — `cast_to_screen`,
   `cctv_wall`, `gev_command`, `camera_snapshot→display`, `percussion`,
   `yt` cast (read-declared but mutating). Reversible UI state —
   door or blanket accepted-risk.
5. **`nesttools-door-google-gdrive`** (low) — `cal.write`,
   `cal.tasks`, `docs.drive`, `docs.archive` gdrive leg. OAuth on
   backend; no door.
6. **`nesttools-devin-dispatch-door`** (medium) — voice `devin`
   (`dev.dispatch`) writes the mddb devin-handoff ledger and spawns
   dispatch outside board-api while `ada_opencode_dispatch` already
   routes through it — inconsistent enforcement for the same
   capability class.
7. **`nesttools-devin-mcp-provider-gates`** (medium) — provider-plane
   decisions: postgres `execute` write-SQL verification, yomi
   `send_message`, playlive `eval`/`self_heal`/uploads, mcp.debug,
   icloud AppleScript, gpu hold/resume, notebooklm mutation check.
   Per-provider: tighter allowlist / door / accepted-risk.
8. **`nesttools-registry-drift-202612`** (medium) — registry missing
   live ada-voice rows: `wp` (merged WP writer — mutating, declared
   read), `wp_update` (manifest `confirmed` mutating — absent!),
   `wp_read`, `wiki_read`, `wiki_search`, `printer`,
   `gesture_controls`, `ada_capabilities`, `ada_consult`,
   `ada_fleet_jobs`, `map_embed`; plus `board.kanban` mislabeled
   `read` while mutating via door, and several `policy: read` rows
   that DO write (wp_post, cpt_post, wp_chat_page, place_report,
   trip_calendar, kk_places public=, voice_fx, yt, vcast_gesture,
   chat_send photo/doc, asset_save, ha_confidence write carve-out,
   agent.persona set/reset). Re-inventory + relabel or re-tier.

### Accepted-risk (no card — genuinely local-only or by-design)

- `access.device_acl` — local `device-grants.json` overlay on the ada
  backend host. No remote surface; a lane compromise already owns the
  box's creds.
- `access.member_keys` — local member-key store; the pwa `/i/<tok>`
  landing is the consumer. Same reasoning; noted because minted keys
  gate member PWA access — if the store moves remote it must move
  behind a door.
- `agent.ops` — local ops/meta (habits, ACL traces, bank ops) +
  mddb ops events; the mddb leg is covered by card 3.
- `media.percussion` — owner_only music layer on the nest display via
  input-bridge; reversible actuation, owner-gated.
- `media.adobe_stock_qc` — picker-server is a single-purpose
  decision recorder (rclone/GDrive stock review); confirm-gated and
  owner-visible by design.
- `audio.voice_fx` — `policy: read`; writes local `voice-fx.json`
  (the card spec's own example).
- `mcp.llama` inference, `mcp.colab*` exec — compute lanes whose
  purpose IS remote execution; `colab_queue_start` already carries
  its own `confirm` param.
- Read-only-in-practice providers: alphavantage, docs_trade,
  context7, kornia, weaviate, health, postgres reads, google_home
  (disabled).

## Identity contract (feeds OPS-1890 / OPS-1891)

**Today.** board-api authenticates transport only: `Tailscale-
User-Login` (per tailnet *user*, e.g. `tonezzzz@github`),
`edge:<cf-email>`, or `local` for loopback. Every agent lane on a
host collapses to that host's identity; every loopback process is
`local`. `from`/`actor` body fields are self-asserted attribution
(`ACTORS={devin,ada,chaba,tony}` + daemon regex on job/publish/wiki
paths) — any caller can claim any actor. The rich identity each lane
actually has never crosses the wire:

| lane | real identity context | what the door sees |
|---|---|---|
| ada-voice / ada-dev | SpeakerSession voiceprint → `person.*`/`user-*`, owner-tier vs secondary, `session_owner_identity`, `acl_decision()` (control_policies + device-grants + bank `allowed_tools`) | host tailnet login or `local` + self-asserted `from=ada` |
| ada-voice-guest | CHABA_ALLOW allowlist + guest-scoped decls (kind=guest) | same |
| ada-ocb | opencode session id + host + card_ref; selection_token/confirmation gates in the bridge | host tailnet login or `local` + `from` |
| devin | dispatch runner host + task_id + session; Devin CLI session | host tailnet login or `local` + `from=devin` |
| devnest executors | reuse devin/ada-ocb surfaces | same as those |
| antigravity | agy account (none configured yet) | — |
| human | tailnet login / CF Access email | the only fully-verified principal |

**Contract proposal — lane-asserted actor envelope.**

1. Every door-bound mutation MAY carry
   `actor: {lane, principal, tier, session, auth, asserted_at}`.
   Doors record it ALWAYS (audit) and may enforce on it once `auth`
   is `signed`.
2. `lane` ∈ {ada-voice, ada-voice-guest, ada-dev, ada-ocb, devin,
   devnest-exec, antigravity, human, service}. `principal` is the
   lane-native id: voice → speaker person slug + `owner|secondary` +
   voiceprint confidence; ocb → opencode session id; devin/dispatch →
   runner host + task_id/session; agy → account; human → tailnet
   login.
3. `auth` ∈ {`transport` (verified tailnet/edge/local — the current
   floor), `asserted` (lane claims, unverified — advisory only),
   `signed` (HMAC/JWT with a per-lane key the door holds in
   `~/.config/secrets/` on idc03 — authoritative)}.
4. Policy: transport identity stays the write floor (who may write at
   all). `asserted` actor is for audit + UX parity — it can drive
   `secondary_allowed`-style narrowing but NEVER grants
   `owner_only`. `signed` actor is required before any door enforces
   a policy tier server-side. `local` loopback callers should be
   treated as trusted-host and REQUIRED to assert `actor` for
   policy-relevant fields (today any local process can POST as
   `tony`).
5. Generators (OPS-1891) emit one shared `assert_identity()` helper
   per lane + a door-side verifier registry (per-lane keys on the
   service host only). Phase-2 proxies (OPS-1890) forward the actor
   envelope unchanged. Assertions should be short-lived (≤10 min)
   to bound replay.
6. `from` derivation: when `actor` is present and `signed`, doors
   derive `from`/attribution from `actor.lane`+`principal` instead of
   trusting the body field.

Until `signed` exists, the honest statement is: **doors enforce
transport + shape; lanes enforce tiers.** The bypass audit above
maps exactly which mutations have no door at all (lane-only) versus
which reach a door but still carry lane-only tier enforcement
(door-enforced rows).

## Registry drift noticed (filed as card 8)

- Missing ada-voice rows (live surface 2026-11-27 catalog vs
  2026-11-18 inventory): `wp` merged writer, `wp_update` (confirmed!),
  `wp_read`, `wiki_read`, `wiki_search`, `printer`,
  `gesture_controls`, `ada_capabilities`, `ada_consult`,
  `ada_fleet_jobs`, `map_embed`.
- `policy: read` rows that mutate: `board.kanban` (via door — safe),
  `cms.wp_post`, `cms.cpt_post`, `cms.chat_page`, `cms.place_report`,
  `cms.trip_calendar`, `places.lookup` (public=), `audio.voice_fx`,
  `media.yt` (cast), `media.vcast_gesture` (mode=),
  `comms.chat_send` (photo=/doc=), `memory.asset_save`,
  `ha.confidence` (write carve-out), `agent.persona` (set/reset).
  Manifest rationale is "member-visible/reversible = read tier" —
  defensible, but the registry should say `mixed` or carry a
  `mutates: true` flag so generators don't mis-declare.

## How to verify

- Re-run the extraction:
  `python3 -c "import yaml; d=yaml.safe_load(open('docs/ssot/infrastructure/ssot.tools.yml')); [print(t['name'],t['policy']) for t in d['tools'] if t.get('policy') not in (None,'read')]"`
- Door list: `REMOTE_WRITE_PATHS` + POST dispatch in
  `scripts/board/board-api.py` (~line 6600); auth in
  `caller_identity()` (~line 423).
- Lane gate names: `docs/kb/agent-tool-federation.md` §"Policy
  enforcement stays at the service layer"; per-tool backend/policy:
  `docs/kb/ada-tools-commands.md` (regenerate via
  `scripts/ada/tools-commands-catalog.py`).
- Finding cards: `nesttools-door-*`, `nesttools-devin-*`,
  `nesttools-registry-drift-202612` on the board.

## Post-audit correction — `dev.dispatch` (2026-12-08, card
`nesttools-devin-dispatch-door` / SEC-1914)

The `dev.dispatch` row above was scored **lane-only** largely on the
`backend:` registry string ("devin-dispatch ledger (mddb devin-handoff)
+ systemd units"). Verified against ada-voice `origin/main` (8983e8e):
the voice `devin` tool's `action=dispatch` has filed an armed kanban
card through board-api `POST /card` — `action={type:dispatch, repo}`,
`queue:true`, `on_exists:queue`, `from:ada` — since ada-voice `f38ea04`
(2026-11-09), nearly a month before this audit ran. The door validates
`action.repo` against the dispatch whitelist plus the executor/lane
contract, and kanban-dispatch claims the card — the same rail
`ada_opencode_dispatch` uses. The spawn leg therefore **terminates at
board-api**; the audit verdict was stale.

Residual lane-only surface — **accepted-risk**, compensating controls
named:

- `action=followup` — ssh `devin-dispatch followup` on tony-dell writes
  `fu-N.txt` into an existing task dir and runs `devin -c` in its
  recorded worktree. It cannot spawn sessions or choose a repo:
  `devin-dispatch` fails closed on unknown task ids. Gated by
  DEVIN_CONFIRMED_TOOLS (confirmed=true + 120s confirm_token,
  server-side in tool_runner) and the secondary-speaker block.
- `action=answer` — writes `answer/<task_id>` to the mddb
  devin-handoff bank directly (the mddb-write leg is already carded
  under `nesttools-door-mddb-writes`) plus the same followup path.
- Playbook dispatch (`devin_dispatch.dispatch(playbook=…)`) still ssh's
  `devin-dispatch start` directly with only the in-lane playbook gate —
  but it is **unreachable from the voice surface**: the `devin`
  declaration is `additionalProperties:false` with no playbook/params
  and `DevinMixin.devin()` never passes them. If a playbook param is
  ever re-exposed it must route through the board first.

Registry `backend:`/`notes:` for `dev.dispatch` in
`docs/ssot/infrastructure/ssot.tools.yml` were corrected to match;
trail doc `docs/ssot/jobs/board/2026-12-08-nesttools-devin-dispatch-door.yml`.

## Post-audit addendum — devin provider verdicts (2026-12-09, card
`nesttools-devin-mcp-provider-gates` / SEC-1915)

Every `kind: provider` row in `ssot.tools.yml` now carries a dated
verdict in `notes:`. Mutating-capable rows were verified against the
live `tools/list` surface (tony-macbook dispatch session) plus repo
source (`mcp-servers/*`, `ansible/files/mcp-scripts/`,
`scripts/mcp_debug/`). Corrections to the provider table above:

- **mcp.postgres — NOT read-only.** The allowlist keeps `pg_query`
  ("Execute a parameterized SQL query") — arbitrary SQL bounded only by
  DB-role grants (grants unverified; pg_connect refused from
  tony-macbook). "filtered read toolset" was wrong → tighten carded
  (SEC-2125).
- **mcp.health — mutating, audit understated it.** Live surface includes
  `restart_service`, `acknowledge_alert`/`resolve_alert`,
  `set_auto_recovery`, `reload_config`, `sync_to_mddb` → tighten carded
  (SEC-2125).
- **mcp.debug — RCE-grade, not "diagnostic exec surface".** `mcp_raw`
  prefix-checks only argv[0] then runs the full string via `bash -c` /
  ssh; `allowed_prefixes` include `python3`, `sed`, `awk`, `xargs`,
  `nohup`, `git` → arbitrary remote exec as `tony` on
  tony_omen/tony_dell/macbook/con01/idc03. Also `mcp_put_file`,
  `mcp_eget`, `mcp_remediate` (systemd restart), `mcp_system`,
  `mcp_ssot_append`, `mcp_vet add=true`. The safe surface already exists
  as the separate `mcp-debug-readonly` server → tighten carded (SEC-2125).
- **mcp.yomi** — allowlist exposes `send_message` (immediate E2EE LINE
  sends), `login`/`login_complete` (device-link flow),
  `collect_messages` → tighten carded (SEC-2125).
- **mcp.playlive** — deployed allowlist (14 tools) exposes
  navigate/click/fill/select/**eval**/state/screenshot + session
  lifecycle; upstream mutators `self_heal` (daemon restart),
  `reload_hosts`, upload/stash/drop verified FILTERED OUT. `eval` +
  `chrome-live reuse_context` can act inside logged-in browser profiles
  → accepted-risk-with-reason, tighten option noted (SEC-2125).
- **mcp.mddb** — live surface far wider than doc CRUD: document
  collection/schema/automation/backup/webhook/secret/scenario/skill
  mutations, `delete_where`, `delete_collection` → lane-only, door
  decision stays with `nesttools-door-mddb-writes`.
- **mcp.icloud** — mcp-icloud@2.1.3 cloud mode on mn01; mutates
  contacts/calendars/mail/reminders under Tony's Apple ID → tighten
  recommended (SEC-2125).
- **mcp.notebooklm** — notebooklm-mcp on mn01 mutates Google
  NotebookLM notebooks (external pkg; per-tool enumeration not
  captured) → accepted-risk-with-reason.
- **mcp.gpu** — `hold_llama`/`resume_llama` (reversible GPU-layer
  toggle) + `generate_image` (writes PNG to caller-chosen output_path)
  → accepted-risk-with-reason.
- **mcp.github / mcp.colab / mcp.colab_upstream / mcp.llama** —
  writes/remote-exec/inference by design → accepted-risk.
- **HA trio + google_home_lan** — 2026-12-08 door verdicts stand;
  live surfaces re-verified 2026-12-09 (ha_home exposes policy-gated
  `ha_call_*_tool` trio + `ha_manage_backup`; michael-* expose the full
  flat ha-mcp surface with `ha_mcp policy.enabled=false`).
- **Read-only verified live:** alphavantage, docs-trade, weaviate,
  kornia (allowlist re-verified), context7; google_home disabled.
- Drift noted: tony-macbook's live github surface showed
  `issue_write_ui`/`pr_write_ui`/`pr_edit_ui`/`get_me_ui` beyond the repo
  `allowlist.github.json` — per-host deployed allowlist copies need
  reconciliation (folded into SEC-2125).

Trail doc: `docs/ssot/jobs/security/2026-12-09-devin-mcp-provider-gates.yml`.

## Post-audit addendum — Google Calendar/Tasks + Drive/Docs verdicts
(2026-12-09, card `nesttools-door-google-gdrive` / SEC-1913)

The four Google rows were re-traced to their real write paths. The
audit's shared premise — "Google OAuth refresh tokens live on the ada
backend hosts; writes go straight to Google APIs" — holds for
**calendar/tasks only**. The drive/docs rows terminate at a service
door the audit did not credit:

- **`docs.drive` — corrected to door-enforced.** All four actions call
  the `doc-archive` service (idc03 tailnet `:11025`, `X-API-Key`):
  search → `GET /v1/drive/search`, show/get → `GET /v1/drive/file/{id}`,
  update → `PUT /v1/drive/file/{id}` (in-place content replace;
  google-native types refused, 25 MB cap). The Drive OAuth — rclone
  `[gdrive]` refresh token under dedicated GCP client
  `gen-lang-client-0694401188` — lives ONLY on idc03; ada backends hold
  `DOC_ARCHIVE_API_KEY`, not Google tokens. Verified live 2026-12-09:
  `/health` → `{"ok":true,"drive":"reachable"}`, unauthenticated
  file/update calls → 401, and the 2026-10-10 session-audit `drive get
  failed` error string is doc_archive.py's FastAPI `detail` format —
  proof the voice tool calls this service. (`stacks/idc01/doc-archive/`
  README §"Drive browse/edit": "Ada's `drive_*` tools call these".)
- **`docs.archive` — corrected to door-enforced.** `action=archive` →
  `POST /v1/archive` (slug regex, ≤50 files, sha256/dhash dedup,
  `gdrive:ada-nest/ada-documents/<YYYY>/<slug>/` + MDDB `documents`
  metadata written server-side); the `documents` bank is
  `writable: false`, so doc-archive is the ONLY write path.
  search/get/print are reads (bank + page streams) plus a local
  print/display leg.
- **`cal.write` / `cal.tasks` — lane-only → accepted-risk-with-reason.**
  These genuinely bypass every door: `backend/google_calendar.py`
  calls the Calendar/Tasks APIs direct with per-identity OAuth refresh
  tokens on the ada backends. Compensating controls verified in SSOT +
  code references: `CALENDAR_WRITE_TOOLS` → `confirmed=true` +
  server-minted `cfm-*` token (120s TTL, `_CONFIRM_RE` voice-affirm
  strip), `ADA_READ_ONLY` kill switch, secondary-speaker block
  (`secondary: false`), per-lane `write:` routing (the kk lane writes
  to HER OWN Google account via the `google-kk` provider). Scopes are
  narrow (`calendar.readonly` + `calendar.events` + `tasks` — no drive)
  and the data is low-sensitivity, mostly-reversible personal
  scheduling. A google-api door would add credential centralization
  but NO tier enforcement until the signed actor envelope exists
  (`nesttools-lane-identity-contract`) — same reasoning as the
  2026-12-08 HA-actuation verdict. Revisit then; flip to door-required
  if the token's scopes widen or calendar sensitivity grows.

Residual shared with every door row: doc-archive's `X-API-Key` is a
shared bearer — the door authenticates the caller holds the key and
validates shape server-side, but cannot verify lane tier
(`DRIVE_CONFIRMED`/`DOC_CONFIRMED`/owner-tier stay in-lane). That is
the identity-contract gap, not a new finding. One optional hardening
noted: `PUT /v1/drive/file/{id}` can update ANY file the whole-drive
token sees — deliberately broad per the service README; an allowlist
narrowing is possible but not required.

Trail doc: `docs/ssot/jobs/security/2026-12-09-nesttools-google-gdrive-verdicts.yml`.
