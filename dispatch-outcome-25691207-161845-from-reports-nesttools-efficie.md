# dispatch outcome — cms-wp-client-door-bypass

## What changed

**ada-voice** (worktree `~/CascadeProjects/ada-voice-wt-25691207-161845-wp-door`,
branch `dispatch/25691207-161845-wp-door`, commit `7b0d221`, unmerged):

- NEW `backend/wp_door.py` — async httpx client for board-api `POST /wp`
  (get/list_posts/tags/create/upsert/update/upload_media/upload_media_path).
  `person=` resolves+ensures member tags server-side; pure helpers
  (`media_local_path`, `paragraphs`, `sniff_media`, `PEOPLE`,
  `PUBLIC_BASE`, `public_url`) moved over from `wp_client` so no write
  path imports it. Env: `BOARD_API` (default tailnet door),
  `WP_DOOR_FROM` (default `ada`).
- Rewired all tools.d WP write paths: `wp_post.py`, `wp_chat_page.py`,
  `cpt_post.py`, `place_report.py`, `ada_render_video.py` (render_job
  ops log). These are the implementation seats of the consolidated `wp`
  tool (action=post|record|place|chat_page) — one rewire covered the
  whole declared surface. `tool_runner/common.py` comment updated.
- `cpt_post` keeps its meta degrade ladder (drop `saved_by`, then all
  meta, on `rest_invalid_meta`) now expressed over door `upsert`/`create`;
  contact/asset slug-upsert idempotency preserved. `wp_chat_page` parent
  ensure maps to slug-keyed `upsert` on `pages`.
- Tests: `test_cpt_post.py`/`test_render_video.py` stub `wp_door`.
  `pytest tests/ -x -q` → **2076 passed, 5 skipped**;
  `scripts/tool-lint.py` clean.

**chaba** (this worktree, committed):

- `scripts/board/board-api.py`: `render_job` added to `WP_POST_TYPES`
  allowlist (needed by ada_render_video); **live-found bug fix** —
  `_wp_get`/`_wp_list` double-encoded commas in `_fields`/`tags`
  (urlencode + wp_api outer `quote()` → WP saw `id%2Cslug` → empty
  rows). Comma-values now appended raw; `fields` validated
  `^[a-zA-Z0-9_,]{1,400}$`. Verified via local `do_wp()` against real WP.
- `docs/kb/board-api-write-door.md`: post_type lists updated.
- `integrations/ada-voice/README.md`: Drop 25 status → writers rewired.
- `docs/ssot/jobs/cms/2026-12-07-cms-wp-client-door-bypass.yml`: job trail.

## Verified live

Against the real door/WP (board-api on idc03 for allowlisted types; a
local instance of this worktree's board-api for `render_job` + the
fields fix — same WP backend either way):

- `wp` post → WP post **id 9703** (publish)
- `wp` record contact → **id 9704** (create + slug-upsert update)
- `wp` chat_page → `chat/web-tony` page **id 9706** (create → idempotent update)
- `wp` place → place report **id 9709** (public publish)
- render_job → `op:create post_type=render_job` accepted, all meta keys
  registered in chaba-boards.php

**Done-condition check:** no `tools.d` write path holds WP creds or
calls `wp_client` — `grep -rn "wp_client" backend/tools.d/` returns only
comments; `backend/wp_client.py` itself remains for non-tools.d callers
but nothing imports it. Read paths (`wp_read`/`wp_update`/cms builtins)
are untouched — owned by SEC-2048 `nesttools-ada-voice-wp-door-rewire`.

## How to verify / follow-through

1. Merge `dispatch/25691207-161845-wp-door` in tonezzz/ada-voice →
   `deploy-ada.sh` (tool-lint + pytest gates already green).
2. Merge this chaba branch → idc03 served-checkout promotion so the
   live `/wp` door gains `render_job` + the fields/tags comma fix
   (until then render_job logs 400 and `fields=`/`tags=` list params
   return empty rows — the converted tools don't use those params).
3. env-strip (`WP_APP_PASSWORD` etc. from ada backend env) stays with
   SEC-2048 after the merge deploys.

lessons:
- board-api `_wp_get`/`_wp_list` double-encoded commas: urlencode the
  dict then let wp_api's outer quote() encode again → `id%2Cslug` →
  empty rows. Comma-joined route params (`_fields`, `tags`) must go on
  the route raw; always live-probe `op:list` with default fields, not
  just `op:create`.
- The "four WP writer tools" were already consolidated into
  `wp(action=...)` path-loading implementation seats — converting the
  seats converts the whole surface; check `_ALIASES` + manifest before
  scoping a tools.d rewrite.
- `upsert` is slug-keyed and can't express wp_client's
  ensure-then-set-parent flow directly — but passing `parent=` on the
  upsert payload works because the door forwards it to WP on both the
  update and create branches.
- render_job CPT meta keys are all registered in chaba-boards.php, but
  the post_type itself wasn't in the door allowlist — allowlist and
  plugin registry are separate gates; check both before live verify.
- Verifying against a locally-run board-api (BOARD_API_PORT env) lets
  you test unmerged door changes end-to-end through the real WP creds
  without deploying.
