# board-api — the unified write door

**Status:** deployed (card `nest-api-unified-mutation-service`, OPS trail
`docs/ssot/jobs/infrastructure/2026-10-23-board-api-unified-mutations.yml`).
Service: `chaba-board-api.service` on idc03, `127.0.0.1:8787`, tailnet front
`https://idc03.taila0626a.ts.net:10000` — Caddy proxies the endpoint paths at
root (`POST /card`, `/comment`, `/action`, `GET /card/<id>`); there is NO
`/apps/board-api/` prefix (it 404s).

## Rule

**Watchers watch, one door writes.** Every mutation an agent needs — kanban
cards, WP lesson/nest_job CPTs, ada-cms-pages report pages, focus-inbox
entries — goes through board-api over HTTP. Agents and runners never hold
WP app passwords or mddb credentials; only the service host has
`~/.config/secrets/wp-boards.env`. Same reason Colab stays credential-free.

Reads are the mirror image: `docs/kb/board-api-read-door.md` — never
pull the 5 MB `/cards` dump for one fact; `/card/<id>` and
`/cards?<filters>&fields=` cover the narrow questions.

## Endpoints (after prefix strip)

| Path | Body | Writes |
|---|---|---|
| `/card` | `{id?, title, column?, spec?, report?, action?, queue?, ...}` | new card YAML + commit |
| **`/card-set`** | `{id, set:{lane?, executor?, model?, tags?, paid_approved?, spec_verified?, priority?, auto_done_when?, autonomy?, ref?}, from, reason}` | routing-field edit on an existing card; `spec_verified`/`priority`/`auto_done_when`/`autonomy`/`ref` are card-level fields admitted on any card (see note) |
| `/comment` | `{id, from, text}` | card comms append |
| **`/attach`** | `{id, filename, payload|b64|data, from?}` (alias `/upload`) | file/photo evidence → `docs/ssot/kanban/attachments/<id>/<file>` + comms link |
| `/request` | `{id, ask, options?, suggested?, to?}` | card `requests[]` |
| `/respond` | `{id, request_id?, answer|option}` | answer a request/ask — idempotent: re-posting the same answer returns `already answered` (200), a different one needs `reopen:true` |
| `/action` | `{id, do: queue|close|hold|retry|claim|move|finish|session}` | card state |
| `/pipeline` | `{id, opt_in?|pipeline?|stage+status}` | CI status block |
| `/patch-relay` | `{id, head, branch?, bundle}` | git bundle spool |
| **`/lesson`** | `{topic, content, level?, source?, next_review?, status?, no_th?, from?}` | WP `lesson` CPT upsert by slug `lesson-<md5(topic)>` + auto-Thai section |
| **`/job`** | `{slug, title?, status?, comms?|note?, parent?, kind?, host?, pack?, runner?, result_ref?, error?, evidence?, verified?, meta?}` | WP `nest_job` CPT upsert (ada-nest queue mirror) — status writes follow `JOB_TRANSITIONS`; `done` requires `result_ref` + verified evidence (OPS-0923) |
| **`/report`** | `{query}` \| `{slug, note, lang?}` \| `{title|slug, content_md, meta?}` | ada-cms-pages search / session-log append / create |
| **`/inbox`** | `{text, label?, priority?, tags?, missing_info?, subtasks?, session?, owner?, safe_to_parallel?}` | `docs/ssot/focus-inbox/<ts>-<slug>.yml` + commit |
| **`/publish`** | canonical `PublicationEvent` (below) \| `{op:"sinks"}` \| `{op:"drain"}` | fan-out to sink adapters: `job`/`lesson`/`report`/`news`/`telegram`/`board`/`json` |
| **`/opencode-command`** | `{op: preview\|validate\|publish\|sync\|verify, name: ada, content?, confirm?, expect_sha?}` | allowlisted OpenCode command file — canonical write + commit queue + atomic idc02 deploy + sha verify (runbook: `docs/kb/opencode-command-publisher.md`) |
| **`/wiki/page`** | `{title|wiki_title, wikitext|text, summary?, markers?}` | guarded raw wiki page write — `Education:`/`Reports:`/`Infrastructure:` titles + configured support templates + pinned UI templates (`Template:Panel`, `Template:PanelChart` + Thai aliases) only; mandatory non-empty readback verify (OPS-2450) |
| **`/wiki/upload`** | `{filename|title, content_b64|text, description?, summary?, comment?}` | MediaWiki `action=upload` — **File: namespace only**, raster+SVG exts, ≤8 MB; imageinfo readback verify (OPS-2450 analog). Chart pipeline: `scripts/wiki-chart-render.py --upload` (card `wiki-rich-docs-standard-charts-media`) |
| **`/wiki/extension`** | `{action: list\|install\|enable\|disable, name?, confirm?}` | MediaWiki extension control via wiki-side Springboard — allowlisted names only, `confirm:true` on mutations, Special:Version + receipt per change |
| **`/wp`** | `{op, post_type?, ...}` — `get`/`list`/`tags` reads, `create`/`upsert`/`update`/`upload_media` writes | wp-boards REST content door (card `nesttools-door-wp-cms-writes`) — posts/pages/place/trip/render_job/expense/contact/reminder/asset; agents never hold WP creds |

## Endpoint notes

- **`/wp` — the wp-boards content door** (card
  `nesttools-door-wp-cms-writes`, SEC-1901): the SEC-1901 audit found
  ada-voice's WP writers (`wp_post`, `wp_update`, `cpt_post`,
  `wp_chat_page`, `cms_publish_page`, `cms_edit`, and the read-declared
  `wp_read`/`cms_read` WP leg) all holding `wp-boards.env` on the
  backend hosts and calling WP REST directly — the exact credential
  posture this door exists to eliminate. `POST /wp` is the generalized
  version of `/lesson`: one op-dispatched endpoint covering every
  agent-writable post type.
  - **Ops:** `get {post_type, id|slug, fields?}` · `list
    {post_type, slug?|search?|status?|tags?|person?|parent?|
    per_page?|page?|orderby?|order?|fields?}` · `tags
    {slug|name|search}` (read-only) · `create {post_type, title?,
    slug?, content?|content_html?, status?, meta?, parent?,
    featured_media?, tags?|person?}` · `upsert` (same + `slug`
    required — update-or-create by slug) · `update` (same + `id`
    required) · `upload_media {filename, content_b64, mime?, alt?}`.
  - **post_type** is the WP REST base, allowlisted to
    `posts|pages|place|trip|render_job|expense|contact|reminder|asset`
    (singular `post`/`page` accepted; `render_job` added
    2026-12-07 for the ada_render_video ops log — card
    `cms-wp-client-door-bypass`). Types with dedicated doors —
    `lesson`, `nest_job`, `report`, `news`, `activity`, `ops_error`,
    `score`, `repeat_ask`, `xlate`, `bench`, `cam`,
    `ops-event` — are refused; their writers stay on `/lesson`,
    `/job`, `/report`, `/publish`.
  - **Private-first:** `status` defaults to `private` on create and
    upsert-create; `publish`/`draft`/`pending`/`trash` are explicit
    opt-ins. On `update`/`upsert`-update an absent `status` leaves the
    current status alone — a meta-only edit never demotes a published
    post.
  - **Content:** `content_html` passes through verbatim (callers that
    already build HTML); `content` is plain text → `<p>`/`<br>`
    paragraphs server-side. Cap 200 KB.
  - **meta** is a string map (keys `^[a-z][a-z0-9_]{0,60}$`, ≤40 keys,
    ≤4 KB values) — shape-validated here; the chaba-boards plugin's
    registered-meta table stays the semantic gate (unregistered keys
    400 with `rest_invalid_meta`, same as today).
  - **tags/person** resolve name → tag id server-side: ensure-create
    on writes (`wp.ensure_tag` semantics), read-only lookup on `list`
    (a missing tag is a 400, never a silent create).
  - **`upload_media`** takes base64 bytes (≤15 MiB, `BOARD_API_WP_MEDIA_
    MAX_BYTES`), posts binary to `/wp/v2/media`, and returns
    `{id, source_url}` for `featured_media` on a follow-up write;
    `alt` sets `alt_text` best-effort.
  - **Identity:** same as every remote door — transport identity +
    self-asserted `from` ∈ {devin, ada, chaba, tony}. The `confirmed`/
    `owner_only` tiers stay lane-side per the audit's identity
    contract; the door cannot tell Tony's voice from a secondary
    speaker's. `op:"upsert"` is naturally idempotent (slug-keyed);
    `op:"create"` is not — callers that retry must upsert.
  - **Client:** ada-voice lanes call it through `backend/wp_door.py`
    (staged drop `integrations/ada-voice`, Drop 25); chaba-side callers
    like `scripts/ada/trip-calendar.py` POST directly with
    `BOARD_API`/`WP_DOOR_FROM` envs.

- **`/card-set` — the routing-field door** (card
  `board-api-card-lane-executor-edit`): corrects `action.lane`,
  `action.executor`, `action.model`, `paid_approved`, and `tags` on an
  existing card — no other card fields are admitted (workflow fields —
  `column`, `requests`, `comms` — are human/producer-owned and move via
  `/action`, `/request`, `/comment`). `spec_verified`, `priority`,
  `auto_done_when`, `autonomy` and `ref` are the exceptions: they are
  card-level fields, so they are admitted
  on ANY card (including manual/backlog cards with no dispatch action —
  the ones the spec-freshness lint nags about and the ones humans used
  to bump by hand-editing served-checkout YAML) and may be set while a
  dispatch runs; `spec_verified` must be `YYYY-MM-DD`, a real date, not
  in the future (`''` clears); `priority` must be in `PRIORITIES`
  `high|medium|low` (`''` clears; case-normalized — card
  `ops-priority-door-and-dedupe` FIX 1, implementing
  `board-api-priority-edit-door`). `auto_done_when` is a string or
  list of ≤10 close-out exprs (≤160 chars each), `autonomy` is
  `t1|t2|t3`, and `ref` is `CAT-NNNN`/`'next'` — refused when another
  card (live or archived) already carries it. `priority` is a human workflow
  field: the door admits it for any actor but every edit is audited in
  comms (`... by <from>: <reason>`), matching `/action`'s self-asserted
  actor model — there is no per-lane auth, so the audit line IS the
  control. Routing fields still require a dispatch action and refuse
  while running/claimed — a mixed `{spec_verified, lane}` or
  `{priority, lane}` set on a non-dispatch card fails closed. `lane` must be in the `/card` whitelist
  (`LANE_MODELS ∪ LANE_EXECUTORS`, minus lanes the catalog
  `infrastructure/ssot.devnest-lanes.yml` marks removed/retired) —
  **`devin` is NOT a lane**: `executor=devin` is how you pin devin.
  `executor` must be in `dr.EXECUTORS`. An empty string clears the
  field (unpin → the queue-time classifier decides).
  `executor=opencode` is envelope-bound (KNB-3541): `/card`,
  `/card-set`, and `/action do=queue|retry` refuse the pin when
  `action.lane_envelope` is absent or empty — the error is
  `action.executor=opencode requires action.lane_envelope — stage
  action.lane_envelope or drop the executor pin`. Live-verified
  2026-12-31 after PR #611 deployed: a `/card` probe carrying that invalid
  pin returned HTTP 400 with the same error and left no card behind.
  `/card-set` does not
  author envelopes; the normal route is to leave `executor` unset and
  pin `lane=free_lane` so queue-time staging derives the envelope, or
  re-pin/clear the executor. A routing edit that invalidates an already
  staged envelope (lane/executor/task_class/agent_profile/
  artifact_contract) must clear or re-pin the executor in the same
  audited call. `tags` takes a
  list (replace; ≤20, each ≤40 chars) or `{add:[], remove:[]}`. A
  non-empty `reason` is required — every edit appends
  `routing edited: <fields> by <from>: <reason>` to comms for audit.
  Refused (400) while `action.status` is running or a runner holds the
  claim; the write runs under the card flock so it can't race a claim.
  An explicit `lane` set drops `lane_source`, making it author-set —
  it wins over `_apply_classify_at_queue` instead of being
  re-classified on the next queue. CLI:
  `board-cli.py card-set CARD --reason "why" [--lane L|''] [--executor E|''] [--tags a,b|--tag-add a --tag-remove b] [--spec-verified DATE|''] [--priority high|medium|low|clear] [--ref CAT-NNNN|'next']`.
- **Degraded-mode opencode recipe** (OPS-3869, proven live
  2026-12-31): while `executor=devin|claude|antigravity` lanes are
  braked, report-shaped cards can be dispatched through the opencode
  `free_lane` as a ~$0.007/run substitute. Procedure per card:
  1. `/card-set {lane: free_lane, task_class: report_triage}` — clears
     any stale/stamped `lane_envelope` when the routing fields change,
     and leaves `executor` unset (queue-time staging derives
     `executor=opencode` + the envelope itself; do NOT pin
     `executor=opencode` — that requires an author envelope and 400s).
  2. Re-queue so `_apply_classify_at_queue` runs the envelope plan.
     **Envelope staging happens ONLY at queue time** — this is the
     trap (KNB-3870): `do=retry` skips classification and `do=queue`
     on an already-queued card is a no-op, so a routing edit on a
     queued card silently never stages. The working path is
     `/action do=hold` (drops to backlog) then `/action do=queue`, or
     `/card` with `on_exists=queue`.
  3. `task_class=report_triage` is REQUIRED for a real report: without
     it the plan can land on the `ops-readonly` profile, which emits a
     fixed host-health fixture regardless of spec (proven false-done,
     OPS-3869 comms). `report_triage` stages `ops-bounded-report`
     (`litellm/gemini-3.5-flash-lite`) which honors the card spec.
  4. Verify the claim: any pool host with OPENCODE_LANES claims it;
     artifact lands under `evals/opencode-lane/out/`, the S3 verifier
     checks it, and merge-sweep auto-closes on `auto_done_when`. A
     ~10s/243s run costs ≈$0.006 — spend shows in SpendLogs under the
     staged model.
  - Vetoes that fall back to `executor=devin` silently (no error —
    the plan just refuses): `mutating-intent` (spec mentions
    implement/edit/render/build — even in a conditional
    "if option (a)" clause), `code-intent`, `task-class-rejected`,
    foreign-repo/host pins. For those, the opencode part must be a
    NEW card with a report-only spec (decision memo / audit), leaving
    implementation on the original devin card.
  - Stage gate: con01=S5, idc02/mn01/tony-omen/tony-dell=S3;
    `ops-bounded-report` runs at S1–S3, so any pool host can claim.
- **`/card` create — coverage-aware dedupe comms** (card
  `ops-priority-door-and-dedupe` FIX 2, 2026-12-19): after a card is
  built, board-api runs an advisory overlap scan and appends
  `possible duplicate/overlap: <ref>` comms (from `chaba`) — it never
  blocks creation. Two signals: (1) the card's id/title/spec tokens hit
  an `event-taxonomy.yml` class that is already `cataloged`/`studied`/
  `verdict` or has owning cards (the comm names the class, its
  status/verdict, and up to 3 owning card ids); (2) the card shares
  ≥2 "rare" tokens (document-frequency ≤15 across all cards, crude
  de-pluralized, ops-boilerplate stopworded) or an id-prefix with a
  live card (`column != done`). Born from the OPS-2704 collision —
  auto-filed event-study cards 17-19 overlapped in-flight scope
  because nobody checked the taxonomy first. Matching is a cheap
  line-scan (no yaml.load of the ~1000-card dir; signature-cached),
  fail-open on any error. Expect ~1-2 advisory refs on a typical
  create; treat them as "look before you dispatch", not proof of a
  duplicate.
- **`action.verify_*` — the held-out verifier contract** (card
  `doc-draft-verifier-semantic-gap`, 2026-11-24): `/card` admits
  `verify_contains`, `verify_sections`, `verify_regex`, and
  `verify_min_terms` on `action` — the doc-draft/artifact-write
  verify.py fixtures read them live off the card at verify time.
  Shapes are validated at the door (sentinels/regex = string or ≤20
  strings ≤300 chars, regexes must compile; `verify_min_terms` =
  `{terms, at_least}` or a bare term list). Before this they were
  silently dropped — no card could declare a sentinel via the API
  (the OPS-1014 miss). See `evals/opencode-lane/PROCEDURE.md`.
- **`/request` options** — `options[]` entries are strings or dicts
  `{id, label, action?}`. A dict option lets the emitter declare the
  answer's consequence at request time: when the answer picks that
  option, `answer-sweep.py` executes `action` verbatim —
  `queue|retry|close|hold|none` (same set as `OPTION_ACTIONS` in
  board-api and `ACTIONS` in answer-sweep). The door rejects dict
  options with no `id`/`label`/`v`/`d` and any `action` outside that
  set — a bad action would dead-letter the answer silently (KNB-0180).
  String options keep working unchanged: the answer's first word is
  looked up in the sweep's VERBS table, and decision answers stay
  flagged for human triage. `board-cli.py request` exposes this as
  `--option 'id|label|action'` (repeatable; action optional).
- **`/action do=queue|retry` and `/card queue:true|on_exists:queue`** —
  human-owned actions are never armed as `action.status=queued`.
  `action.type=manual`, `action.executor=manual`, an explicit
  `action.lane=manual`, or a type outside `dispatch_repos.SERVED_TYPES`
  parks the card at `idle`/`failed` with `awaiting_action` plus a comms
  reason; `GET /queue` reports those separately under `human_waiting`
  (`kind: human|unserved`, `owner`, `next_action`) instead of mixing them
  into claimable `queued` (KNB-0013). The same guard covers the
  `do=finish` failure auto-retry — a human-owned card is parked at
  `idle`+`awaiting_action`, never re-armed. On the Board surfaces the
  wait is labelled, not hidden: board2's Needs Tony band lists
  `awaiting_action` cards with owner + reason + next action (and the
  card-cycle pane's claim reason says `queued but <why>` for legacy
  queued-but-unclaimable cards), while the classic board's needs-you row
  shows the same reason via `waitReason()` and suppresses the queue
  button. `board-invariants.py` Q1 flags any `status=queued` card that
  can never be claimed — manual executor/lane/type, unknown executor,
  unserved type — after the 24h grace window.
- **`/card` queue default — agent-filed follow-ups auto-arm** (card
  `ops-loop-closure-batch` FIX 1 / OPS-2688, 2026-12-20): `queue` absent
  no longer always means unarmed. A create with `from=devin` (dispatch
  rails and interactive sessions share the actor), `column` backlog
  (the default), and a non-empty `spec:` lands
  `action.status=queued` in the same locked write — the OPS-2688
  follow-up shape that used to sit invisible until a human queued it
  (~2h dark on `lab-set-52w-high-paper`). `queue:false` is the explicit
  opt-out; `from=tony|ada|chaba` filings, spec-less cards, and
  non-backlog columns keep the old explicit `queue:true` contract.
  The same guards apply — a manual/human-owned action is refused to
  `idle`+`awaiting_action`, and an auto-arm the queue-time classifier
  resolves to `manual` parks identically; the "auto-armed at create"
  audit comm only lands when the card actually stays queued. Daemons
  that file triage cards as `from=devin` with a spec
  (`opencode_session_audit.py`, `ada/session-audit.py`) pass
  `queue:false` explicitly to keep filing unarmed.
- **`/action do:queue|retry|close|hold` — verify-or-loud** (card
  `board-api-queue-write-verify-lost-race-f85f2f`, 2026-11-24): the
  response no longer fires on write-and-hope. After the flock releases,
  board-api flushes the queued commit (bounded
  `BOARD_API_ACTION_VERIFY_S`, default 8s), re-reads the card, and
  compares a fingerprint of the mutated fields (`column`,
  `awaiting_action`, `action`, `claim.session`) against both the
  written state and the pre-write state. Written-state + porcelain-clean
  → `200 {"verified": true}`. Pre-write state → an autostash pop (or
  equivalent) already reverted the write: the verb is re-applied once
  under the flock and re-verified (response notes
  `write re-applied after pull race`). Anything else — still dirty, a
  concurrent writer's third state, a failed re-read — answers `503`
  with `verified:false` so the caller retries instead of believing a
  `queued` that isn't there. `BOARD_API_ACTION_VERIFY_S=0` restores the
  old fire-and-forget. Belt-and-suspenders on the git side:
  `git-safe-pull.sh` now preserves the stash side (stage 3) of card
  autostash-pop conflicts as `<card>.local-conflict-<ts>` before
  resolving upstream-wins, and `reconcile-local-conflicts.py` folds it
  back — modify/modify card conflicts still union-merge inline via the
  card-union driver; the sidecar covers modify/delete and driver
  failures. Ops note: a `503` from `/action` means "mutation may or may
  not have landed — retry"; `queue`/`retry` are idempotent so a retry
  converges (`already queued` verifies trivially).
- **`/action do=session {host, task_id}`** — the claiming runner's
  launch report (card `board-api-session-delivery-task-id`,
  2026-12-13): runner-agent posts it right after `start_task` returns
  so `action.task_id` + `claim.session` carry the session binding.
  `task_id` is board-owned — `ACTION_KEYS` refuses it at the spawn
  door — so this is the only post-claim write for it. Refused (400)
  unless `action.status=running`, the posting `host` canon-matches
  `action.runner`, and `task_id` matches `[A-Za-z0-9_-]{1,120}`; a
  second, different tid is refused (`session already attached`), the
  same tid re-posts idempotently. Without the stamp,
  `_deliver_to_session` (/respond + tony/ada /comment) falls back to
  merge-sweep's resolution order — `claim.session` → newest comms
  `devin-task-<id>` → runner-agent `state.json` on the runner — via
  the shared `dispatch_repos.session_task_id`.
- **`/attach`** — card file/photo evidence
  (`board-attachments-photo-image-evidence`, 2026-11-17). `payload` is
  base64 (a `data:` URI prefix is stripped); `filename` is sanitized to
  `[A-Za-z0-9._-]` and must end in an image/pdf/video/text/archive
  extension — anything servable as an executable content-type
  (html/svg/js) is refused. The file lands at
  `docs/ssot/kanban/attachments/<card-id>/<name>` — inside the repo, so
  it commits and propagates like card YAML (same flock, one commit with
  the card) — and a comms entry links it:
  `attachment: <repo-path> — <name> (N B)`. Collisions suffix `-2`/`-3`
  unless the bytes are identical (idempotent re-post). Cap
  `BOARD_API_ATTACH_MAX_BYTES` (12 MiB decoded). The board UI can't see
  that tree — `/srv/public` is all the web container mounts — so every
  `render-board2.py` run mirrors it into
  `stacks/web/public/apps/board2/attachments/` (gitignored), where
  Caddy's file_server exposes `attachments/<id>/<file>`; board2 renders
  a 📎 count badge on the tile, an Attachments thumbnail strip in the
  card modal, and inline thumbs under any comms entry that carries a
  repo path.
- **`/job`** — `status` ∈ `queued|claimed|running|done|failed|stalled|
  cancelled`; `comms`/`note` appends `{at,from,text}` to a JSON log in
  `meta.comms` (cap 200); `parent` accepts a post id or a sibling job slug
  (job trees). `from` accepts actors or daemon/host names (`queue-mgr`,
  `tony-dell`). queue-mgr (`scripts/ops/queue-mgr.py`, tony-dell
  `queue-mgr.timer` 5m) mirrors `gdrive:ada-nest` queue/packs state
  through this — Colab workers and watchers never write.
  **Lifecycle contract (OPS-0923):** status changes follow
  `JOB_TRANSITIONS` — terminal `done`/`cancelled` exit only via
  `queued`/`failed`, and `done` requires `result_ref` plus verified
  artifact evidence (`evidence[]`, `verified:true`, or
  `confidence=verified`); violations are HTTP 400 before any WP write.
  `meta.status` is an alternate carrier for the same field — it is
  folded into the gated status (a top-level/meta disagreement is a
  400), so it cannot bypass the contract. queue-mgr sends the pack
  `done` marker as `evidence[]` on every done write.
  Accepted evidence persists to `meta.evidence` +
  `meta.artifact_verified`. Read side: `GET /nest-jobs?slug=&limit=
  &comms=1` lists the mirror for reconciliation
  (`scripts/ops/nest-job-reconcile.py`).
- **`/lesson`** — same semantics old `scripts/lesson-add.py` had (which is
  now a thin CLI client of this endpoint): upsert by topic slug,
  `learned_at`/`next_review`/`status` preserved on re-file, Thai section
  appended unless `no_th` (gemini flash-lite, best-effort — a translation
  failure returns EN-only, never a failed write).
  The board-api Thai translation now uses the LiteLLM virtual key
  `LITELLM_KEY_MDDB` and the explicit free-only deployment
  `gemini-3.5-flash-lite-free`; it has no paid fallback. The Gemini REST
  helper accepts a per-call gateway URL override so this path does not
  depend on a process-global `GEMINI_BASE_URL`. Missing key, gateway error,
  or free-tier quota exhaustion still degrades to an English-only lesson.
  Rich-docs slots (2026-12-19, card `wiki-rich-docs-standard-charts-media`):
  `meta.diagram` / `meta.chart` pass wikitext through to
  `Template:Education`'s optional params — use them for a
  `{{#mermaid:…}}` diagram or a `[[File:Chart-….svg]]` embed uploaded via
  `/wiki/upload`; bodies may also embed `{{Panel}}` callouts directly.
  Every explainer/evidence page should follow the panel anatomy +
  source/verified footer in `docs/kb/wiki-panel-ui-standard.md`.
- **`/report`** — the report-integration duty: `mode` optional, inferred
  from fields. `query` → candidate slugs; `slug+note` → session-log append
  (reuses `cms-report-note.py` logic — managed block + writer-contract
  meta merge + index regen); `title+content_md` → create a new page.
- **`/inbox`** — lands a `docs/ssot/focus-inbox/` YAML in the TEMPLATE
  shape; runs under the card flock with the same atomic-write +
  immediate-commit discipline as cards.
- **`/wiki/page`** — the escape hatch for support pages the kind-gated
  sinks can't reach (portal/index/host pages, the Education/Report
  templates). `WIKI_PAGE_PREFIXES` in board-api allowlists
  `Education:`/`Reports:`/`Infrastructure:` titles plus the configured
  template names; everything else (main space, `News/`, `PrivateNews:`,
  other namespaces) is refused so this can't become a backdoor around
  the News review gate. Prefixed titles additionally verify via siteinfo
  that the namespace is really registered — an unregistered prefix is
  rejected instead of littering main space. `Infrastructure:` (ns 3000)
  was added 2026-11-20 (card `wiki-page-door-infrastructure-namespace`)
  for host pages like `Infrastructure:Hosts/tony-dell/Backup-and-Recovery`;
  it's Lockdown-protected, so the write only succeeds because the door's
  wiki account sits in the inhouse/sysop group — the allowlist is a
  guard, not an ACL grant. Since 2026-12-19 (card
  `wiki-rich-docs-standard-charts-media`) the door also admits the
  pinned panel-UI templates `Template:Panel`, `Template:PanelChart`
  (+ `แม่แบบ:` aliases) via `WIKI_UI_TEMPLATES` — still no generic
  `Template:` writes. Every write is followed by a mandatory
  non-empty readback (OPS-2450, `pub.verify_wiki_readback` — size>0,
  submitted-text match, optional `markers[]` ≤20×300 chars); a blank or
  divergent stored revision returns 502 instead of 'success'. Same
  helper guards every `/publish` wiki sink — runbook:
  `docs/kb/wiki-write-readback.md`.
- **`/wiki/extension`** — the controlled extension-management door
  (card `wiki-extension-control-plane`). `action` is
  `list|install|enable|disable`; `list` needs no confirm and returns
  the siteinfo extension table plus the approved-name allowlist
  (CategoryTree, Mermaid, MsUpload, MultimediaViewer, Cargo, PageForms,
  Lockdown — Graph/Drawio/arbitrary repos are refused). One extension
  per call; mutations require `confirm:true` (400 otherwise — list
  first, then confirm). Springboard stays server-side: callers never
  pass repo/branch/commit/delete parameters. Each mutation captures
  Special:Version + the extension table before/after, verifies the
  change is reflected, and writes a receipt to
  `~/.local/state/board-api-wiki-ext/` on the service host
  (`BOARD_API_WIKI_EXT_STATE` overrides). Mutations are idempotent:
  when the extension is already in the requested state (present for
  install/enable, absent for disable — siteinfo lists enabled
  extensions only) the door verifies the end-state and returns
  `verified:true, no_op:true` with a receipt without calling
  Springboard. Otherwise Springboard errors or an unverified result
  surface as 502 — the door never claims an install that didn't
  happen. Wiki credentials stay in
  `~/.config/secrets/wiki-h3-gizmo.env` on idc03; agents (Ada voice,
  ada-ocb `ada_wiki_extension(s)`, OpenCode) reach it only through this
  endpoint.

## /publish — the provider-neutral publication door

`POST /publish` takes one canonical `PublicationEvent` and fans it out
to registered sink adapters (`scripts/board/publication.py`). The
legacy endpoints are the compatibility adapters onto the same provider
writes — `/publish` routes through `do_job`/`do_lesson`/`do_report`
themselves, so WP is only one adapter and any second sink receives the
same event. Agents still never call WP REST or hold credentials.

**Event:** `kind` (progress|milestone|report|lesson|news|alert),
`title`, `source` (producer, required), `body` (required for
lesson/report/news), `project`/`job`/`card` refs, `parent`,
`evidence[]` (required for `news`), `confidence`
(observed|measured|verified — `public` news requires `verified`),
`visibility` (private|members|public — **private-first default**),
`audience[]`, `media[]`, `occurred_at`, `event_id`,
`idempotency_key` (auto-derived if absent — identical events dedupe),
`sinks[]` (explicit subset; else kind defaults), `force`, `meta{}`
(provider extras: `job_status`, `topic`, `level`, `report_slug`,
`tg_thread_id`, `qc`, `sha256`, …).

Telegram delivery stays private-first and concise: `TelegramSink` sends
the rendered text plus `project_id`/`card_ref`/`job_ref` to the DevNest
relay unless `meta.tg_thread_id` explicitly pins a thread. The relay
resolves those refs through its project topic registry (manifest-backed),
so bound project events land in the project forum topic instead of
General; explicit project/card refs with no active binding are refused,
while unmatched non-project job refs keep the legacy General behavior.
A refused delivery retries via the outbox then dead-letters — the fix is
a binding, not a resend: create a `PRJ <project-id> — <title>` forum
topic in DevNestHA and a
`~/.local/share/devnest/projects/<id>/project.json` manifest with a
`topic{thread_id,…}` block (the relay reconciles it into topics.json);
card-scoped chaba-board lifecycle events carry `project:"chaba"` and
land in the `PRJ chaba — board ops` topic (OPS-1386, thread 100).
Artifact-style events should put Drive/file refs in `media[]` or
`evidence[]` and QC/hash details in `meta` — the Telegram renderer shows
short refs/metadata, never source binaries.

**Kind → sinks (defaults):**

| kind | sinks | note |
|---|---|---|
| progress | `job`, `board` | heartbeat-class: throttled, never TG |
| milestone | `job`, `board`, `telegram` | |
| report | `report`, `board` | dossier needs `project` slug |
| lesson | `lesson` | Education CPT |
| news | `news`, `board`, `telegram` | evidence required |
| alert | `telegram`, `board`, `job` | |

**Job-sink contract (OPS-0923):** the `job` sink fires only for events
with an explicit `job` ref — card/project-scoped events audit via the
`board` sink and never mint `nest_job` posts. Status is never implied
by kind beyond liveness hints: `progress`→`running`, `alert`→`stalled`,
`milestone`→no status change (a milestone is a checkpoint, NOT
terminal evidence). `meta.job_status` is the explicit override; any
`done` assertion hits the same `result_ref` + verified-evidence gate
as `/job` — a rejection is a per-sink `skipped` receipt
(`job status rejected: …`), never outbox-retried, while sibling sinks
still deliver. `evidence[]` and `confidence=verified` pass through to
the job write (`result_ref` defaults to `evidence[0]`).

**Guards:** idempotent on `idempotency_key` (deduped replies carry the
stored receipts); outbox under `~/.local/state/board-api-publish/`
retries failed sinks (30s×2ⁿ ≤30m, dead-letter after 5); capability
checks per sink (`{op:"sinks"}` reports surfaces/kinds/evidence);
noise policy throttles progress per (sink,topic) 15m, telegram floor
10m/topic, identical alerts 60s (`force:true` bypasses noise only —
never visibility); visibility gates sinks by surface class (private →
board+json only; members → +WP private posts/TG; public → +publish
status). Receipts are per-sink `delivered|queued|skipped|suppressed`
with reasons — a `502` still means the door itself failed.

State: `$BOARD_API_PUB_STATE` (default `~/.local/state/board-api-publish/`):
`delivered.json`, `events.jsonl` (ledger), `outbox.jsonl`, `dead.jsonl`,
`noise.json`. Env: `PUB_TELEGRAM_URL`, `PUB_PROGRESS_MIN_S`,
`PUB_TG_MIN_S`, `PUB_ALERT_MIN_S`.

```bash
curl -sX POST https://idc03.taila0626a.ts.net:10000/publish \
  -H 'Content-Type: application/json' -d '{
    "kind":"milestone","title":"Pilot A passed","job":"fl-pilot-a",
    "card":"devnest-fl-pilot-report","project":"devnest",
    "source":"devin","visibility":"members","confidence":"verified",
    "body":"Free lane merged with zero tokens.",
    "evidence":["docs/reports/devnest-free-lane-pilot-a.md"]}'
```

## Auth, locks, errors

- Same write gate as cards: `Tailscale-User-Login` (tailnet), loopback
  caller, or the CF edge key. Machine-to-machine tailnet calls carry the
  node identity automatically.
- Remote-backed endpoints (`/lesson`, `/job`, `/report`, `/publish`)
  serialize under `/tmp/board-api-wp.lock` — NOT the card flock — so a
  45s WP round-trip never stalls `/comment`. `/inbox` uses the card
  flock (repo write); `/publish`'s `board` sink takes the card flock
  nested inside WP_LOCK (order is always WP_LOCK→LOCK, never reversed).
- Errors: `400` validation, `403` identity, `502` upstream (WP/mddb down —
  the body names the failing route), `500` unexpected. WP credentials are
  read lazily per call — a missing `wp-boards.env` fails only the
  WP-backed endpoints, not the service.

## Callers

```bash
# lesson (was: scripts/lesson-add.py with wp creds — now credless)
python3 scripts/lesson-add.py --topic "X" --content-file /tmp/l.html

# direct POST
curl -sX POST https://idc03.taila0626a.ts.net:10000/job \
  -H 'Content-Type: application/json' \
  -d '{"slug":"thonburian-bench","status":"done","kind":"pack",
       "comms":"finished in 98s","from":"queue-mgr"}'
```

`scripts/lesson-add.py` resolves the door via
`dispatch_repos.board_api_base()` (`BOARD_API` env →
`https://idc03.taila0626a.ts.net:10000`).

## Deploy dependency

`/job` needs chaba-boards **v0.9.0** (`nest_job` CPT) deployed to WP —
repo change is in `integrations/wp-boards/chaba-boards.php`; deploy via
`scripts/wp-boards/deploy-plugin-zip.sh` from tony-omen (wp-admin upload,
Tony-approved per plugin bump). Until then `/job` returns 502
`rest_post_invalid…` — `/lesson`, `/report`, `/inbox` are independent of it.

Tests: `python3 scripts/board/board-api.py --selftest` +
`tests/board/test_board_api_mutations.py`.
