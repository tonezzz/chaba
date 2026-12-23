# Dispatch outcome — nesttools-door-wp-cms-writes (SEC-1901)

## What changed

Implemented fix direction (a): board-api now owns the wp-boards content
surface via a new `POST /wp` door, so agent-facing WP writes serialize
under the same `WP_LOCK` + bounded-run discipline as `/lesson`, `/job`,
`/report`, `/inbox`, `/publish`, `/wiki/*`.

Commit `c6a8a4b8723` on `dispatch/20261207-141941-finding-from-docs-reports-nest`
(6 files, +1163/-84):

- `scripts/board/board-api.py` — `do_wp` handler + `/wp` route. Ops:
  `get`, `list`, `tags` (read-only), `create`, `upsert` (slug-keyed,
  idempotent), `update` (by id), `upload_media` (base64 JSON, capped by
  `BOARD_API_WP_MEDIA_MAX_BYTES`, default 15 MiB). Post-type allowlist:
  `posts|pages|place|trip|expense|contact|reminder|asset`. Plain-text
  `content` -> `<p>/<br>` server-side; `content_html` verbatim. `meta`
  string map gated by the chaba-boards plugin's registered-meta table.
  `tags`/`person` resolve name -> tag id server-side (ensure-create on
  writes, lookup-only on list). `status` defaults private on create;
  update keeps current status unless passed. `wp_api()` refactored with
  a shared creds helper feeding REST + media paths. Route-aware selftest
  fake added; `--selftest` prints `selftest ok`.
- `scripts/ada/trip-calendar.py` — `wp_publish_rollup` door-ified:
  `_wp_env`/`_wp_post` replaced by a `_wp_door` helper posting
  `op=upsert`; consumes the door's `link` field. No `wp-boards.env` /
  `WP_APP_PASSWORD` reads remain.
- `integrations/ada-voice/backend/wp_door.py` (NEW, Drop 25) — async
  httpx client for `/wp` with `configured()`/`env()` shims preserving
  `wp_client` call shapes; `{ok,...}` tool-run convention. Env:
  `BOARD_API` (default tailnet door), `WP_DOOR_FROM` (default `ada`).
- `integrations/ada-voice/README.md` — Drop 25 section: door contract,
  rewire spec (Option A: rewrite `wp_client` guts to delegate; Option
  B: repoint the four writers), env-strip steps.
- `docs/kb/board-api-write-door.md` — endpoint table + `/wp` runbook.
- `docs/ssot/jobs/board/2026-12-07-nesttools-door-wp-cms-writes.yml` —
  trail doc with per-tool door/accepted-risk status.

## Result / scope boundary

DONE WHEN has two halves. **Chaba half: done** — the door exists,
in-repo callers are migrated, docs/registry trail filed. **ada-voice
half: cannot land from this worktree** — `tools.d/cpt_post.py`,
`wp_update.py`, `wp_read.py`, and `realtime_provider`
`cms_publish_page`/`cms_edit` live in `tonezzz/ada-voice`, and stripping
`WP_APP_PASSWORD` from backend env is a governed deploy step. Filed
follow-up card **SEC-2048** (`nesttools-ada-voice-wp-door-rewire`,
backlog) with the full rewire spec; the DONE WHEN "no ada backend env
carries WP_APP_PASSWORD" closes there. `cms.trip_calendar` is already
door-backed end-to-end (chaba half migrated; ada tool wraps it).
Registry rows in `ssot.tools.yml` intentionally untouched — updating
them now would claim an unwired state; noted in the trail doc for the
follow-up.

## How to verify

- `python3 scripts/board/board-api.py --selftest` -> `selftest ok`
- `python3 scripts/ada/trip-calendar.py --help` -> clean; grep shows no
  `wp-boards.env`/`WP_APP_PASSWORD` reads (docstring mentions only)
- `python3 -c "import ast; ast.parse(open('integrations/ada-voice/backend/wp_door.py').read())"`
- Card comms + SEC-2048 filed on the board.

lessons:
- The write/edit tools intermittently lose new untracked files in this dispatch worktree (wp_door.py and the trail yml each vanished once); verify with ls+git status immediately and rewrite via shell heredoc if needed.
- edit is unreliable on the ~400KB board-api.py — splice large blocks via a temp file + Python instead.
- Multi-line plain-scalar YAML keys (a key: split across continuation lines) parse-fail; use quoted list items for status maps in job trail docs.
- urllib.request already exposes urllib.error — no separate import needed for HTTPError handling.
