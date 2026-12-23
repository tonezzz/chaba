# Dispatch outcome — nesttools-ada-voice-wp-door-rewire (2026-12-10)

## What changed

**ada-voice** — branch `dispatch/20261210-102518-wp-door-rewire` @ `77b6d10`,
pushed to origin, UNMERGED (merge + `deploy-ada.sh` is the follow-through):

- `backend/wp_client.py` **deleted** — the direct `wp-boards.env` REST
  client is gone. `backend/wp_door.py` (new) is the only WP client:
  async httpx `POST /wp` to board-api with the old call shapes preserved
  as helpers (`PEOPLE`, `PUBLIC_BASE`, `media_local_path`, `sniff_media`,
  `https`, `paragraphs`, `find_page`, `ensure_page`; `POST_TYPES` incl.
  `render_job`).
- Rewired to the door: `tools.d/wp_post.py`, `wp_chat_page.py`,
  `cpt_post.py`, `place_report.py`, `ada_render_video.py` (render_job
  log). `person=`/`tags=` resolve server-side; CPT record kinds keep
  `saved_by` meta and deliberately pass no tag fields (no taxonomy).
  The meta degrade-on-400 ladder (saved_by → all-meta) is preserved on
  both create and update paths.
- The staged `wp_read`/`wp_update` drops **landed door-ified** in the
  same branch: manifest rows (`policy: read` / `confirmed`),
  `tool_guide.yml` entries, `ssot.tool-surface.yml` coverage_debt rows.
- `tests/test_cpt_post.py` + `tests/test_render_video.py` repointed at
  `wp_door`; comments in `wp.py`/`manifest.yml`/`common.py` updated.

**Audit correction:** `cms_publish_page`/`cms_edit` do NOT write WP —
`tool_runner/cms.py` writes MDDB `ada-cms-pages` only (zero `wp_client`
imports under `tool_runner/`). The 2026-12-06 write-door audit's claim
was stale; `ssot.tools.yml` `backend:` fields for `cms.publish_page` /
`cms.edit` corrected to `mddb ada-cms-pages`. `place_report` /
`kk_places` / `trip_calendar` / `map_embed` inherit via
`cms_publish_page` + chaba `trip-calendar.py` (already door-ified) —
nothing to rewire.

**chaba** — commit `6cf4f9e` on the dispatch worktree branch:

- `integrations/ada-voice/`: staged `wp_read.py`/`wp_update.py`/
  `wp_door.py` synced to the landed versions; `manifest.wp_*.yml` +
  `tool_guide.wp_*.yml` credential notes updated; README Drop 25 status
  → FULL rewire.
- `docs/ssot/infrastructure/ssot.tools.yml`: `backend:` strings for
  `cms.wp_post`, `cms.chat_page`, `cms.cpt_post`, `cms.place_report`,
  `media.render_video`, `cms.wp_read`, `cms.wp_update` now say
  board-api `/wp` via `wp_door` (pending merge+deploy noted).
- Trail: `docs/ssot/jobs/cms/2026-12-10-ada-voice-wp-door-rewire.yml`.

## Result / verification

- Prior attempt's branch `dispatch/25691207-161845-wp-door` was **lost
  unmerged** (absent from origin) — this dispatch redid the work.
- ada-voice: 97 targeted tests pass (`test_cpt_post`, `test_wp_tool`,
  `test_render_video`, `test_tool_audit`); full suite reached 1496
  passed before the tool-lint stop (since fixed); `scripts/tool-lint.py`
  clean — 76 declared tools.
- Live door check from this host: `wp_door.list_posts('posts')` and
  `wp_door.tags(slug='tony')` against
  `https://idc03.taila0626a.ts.net:10000/wp` both returned `ok: true`.

## NOT done (gated on merge+deploy — documented in trail + card comms)

- Strip `WP_SITE_URL`/`WP_APP_USER`/`WP_APP_PASSWORD` from
  `~/.config/secrets/wp-boards.env` on ada service hosts — governed
  deploy step; doing it before the door-ified build is live would break
  WP writes. `wp_agent_users.env` stays server-side in board-api.
- Flip `cms.wp_read`/`cms.wp_update` registry `status: staged → active`
  once deployed.

## How to verify

- `cd <ada-voice> && git log dispatch/20261210-102518-wp-door-rewire`
  → `77b6d10`; `grep -r wp_client backend/` → no imports (module gone).
- After merge+deploy: `curl -X POST $BOARD_API/wp -d '{"op":"list",...}'`
  still works; ada lanes no longer read `wp-boards.env`.

lessons:
- Dispatch branches can be lost unmerged — verify `git ls-remote origin`
  for the prior branch before redoing work; a card comms "DONE" claim is
  not proof the branch exists.
- Write-door audit `backend:` strings lie — cms_publish_page/cms_edit
  were flagged as wp_client writers but write MDDB only; trace imports
  in tool_runner/, don't trust the registry.
- When deleting wp_client, port its pure helpers (PEOPLE,
  media_local_path, https, paragraphs, find/ensure_page) into wp_door —
  every writer imports them through the `wp` alias.
- tool-lint gates description length (≤4 lines/300 chars) and scenario
  coverage — new tools.d decls need coverage_debt rows until scenarios
  land.
- Cross-repo dispatch work: ada-voice's origin is HTTPS without creds
  on con01 — push dispatch branches via `git@github.com:` URL (deploy
  key works); never push main.
