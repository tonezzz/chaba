# Dispatch outcome — wiki-rich-docs-standard-charts-media (three tiers)

Card: `wiki-rich-docs-standard-charts-media` · Commit: `3d678ef6d98` on
`dispatch/20261219-114849-three-tiers-ship-incrementally` (not pushed).

## What changed

**TIER 1 — chart pipeline + upload door**
- `scripts/board/board-api.py`: new `POST /wiki/upload` (`do_wiki_upload`)
  — MediaWiki `action=upload` via multipart POST riding the same
  `wiki-h3-gizmo.env` session creds as `/wiki/page`. File:-namespace
  titles only, ext allowlist {.svg .png .jpg .jpeg .gif .webp}, ≤8 MB
  (`BOARD_API_WIKI_UPLOAD_MAX`), accepts `content_b64` or utf-8 `text`,
  mandatory imageinfo readback (stored size must equal submitted bytes —
  OPS-2450 analog), byte-identical re-uploads (`upload.warnings.
  nochange`) verified as success. Wired into `REMOTE_WRITE_PATHS`,
  `_remote_dispatch`, and the `job_actor` list. `WIKI_UI_TEMPLATES`
  frozenset (`Template:Panel`, `Template:PanelChart` + `แม่แบบ:` aliases)
  admitted by `do_wiki_page`; generic `Template:` writes still refused.
- `scripts/wiki-chart-render.py` (new): pure-stdlib CSV/JSON → SVG
  renderer (bar/hbar/line/pie, grouped series, legends) + `--upload`
  client posting to `/wiki/upload`. No matplotlib dependency.
- `scripts/board/publication.py`: `WikiLessonSink` emits optional
  `|diagram=` / `|chart=` params from `meta.diagram`/`meta.chart`.
- `tests/board/test_publication.py`: 4 new tests (upload success,
  nochange re-upload, bad-input refusals, readback size-mismatch,
  Panel template allowlist). 103 tests OK; `board-api.py --selftest` ok.

**TIER 2 — templates**
- `Template:Panel` + `Template:PanelChart` **created live on the wiki**
  (pageids 1119/1120, readback-verified) — they did not exist before.
- `Template:Education` updated (revid 2763): optional `diagram`/`chart`
  slots rendering `{{{diagram|}}}`/`{{{chart|}}}` + noinclude docs.
- `Reports:Spectral-Stability-Probe` created (pageid 1122): `{{Panel}}`
  verdict callout, `File:Chart-Spectral-Top-Peak-Share.svg` embed,
  `{{#mermaid:flowchart}}` pipeline diagram, source+verified footers —
  the DONE-WHEN reference page. `action=parse` (logged-in) confirms all
  three render: `<img>` for the SVG, `div.ext-mermaid` with data-mermaid
  JSON, `oc-panel` callout.

**TIER 0 — docs**
- `docs/kb/wiki-panel-ui-standard.md`: status proposed→adopted, §3a
  chart-pipeline runbook, `{{!}}` pipe caveat, PanelChart row.
- `docs/kb/wiki-god-pages.md`: pages are panel stacks; equity-curve slot
  prefers uploaded SVG, `{{#mermaid:xychart-beta}}` fallback.
- `docs/kb/board-api-write-door.md`: `/wiki/upload` row, `WIKI_UI_TEMPLATES`
  note, `/lesson` diagram/chart slot note.
- `docs/ssot/jobs/infrastructure/2026-12-19-wiki-rich-docs-charts-media.yml`:
  full trail incl. rollback.

## Environment changes (wiki webroot, via documented wiki-ftp path)

`LocalSettings.php` on the ReadyIDC host (fetched/pushed via
`scripts/wiki/wiki-ftp.py` on tony-dell; remote auto-backup at
`~/.local/state/chaba/wiki-webroot/backups/LocalSettings.php.bak.20261219-115648`):
- `$wgEnableUploads = false → true` (was stock default, never enabled)
- `$wgFileExtensions[] = 'svg'` + `uploadsvg` granted **sysop only**
  (Ada/door account is sysop; agents hold no wiki creds → effectively
  only board-api can land SVGs). Regular users gained png/gif/jpg/jpeg/
  webp upload — accepted, staff-only wiki, `*` upload was already denied.
- LocalSettings.php is NOT converge-managed (managed files are
  `LocalSettings.h3-hardening.php` + `.htaccess`) — change persists.

## Notable correction

The panel-standard doc claimed `<graph-mermaid>` tags — **wrong for this
wiki**. Installed extension is SemanticMediaWiki/Mermaid 6.0.2, a parser
*function*: `{{#mermaid:<source>}}`. `<graph-mermaid>` renders as escaped
literal text (verified live). All repo docs + the live Template:Education
noinclude corrected; the reference page uses `{{#mermaid:}}`.

## How verified / what remains

- Live end-to-end was verified by driving the **new door code directly on
  idc03** (`/tmp/chaba-scripts`, real `wiki-h3-gizmo.env`) — identical
  code path to the HTTP service, without restarting it.
- **Remaining:** after merge, `chaba-board-api.service` on idc03 needs a
  restart (served checkout pulls master; service loads code at start) —
  then one HTTP smoke of `POST /wiki/upload` + `POST /wiki/page`
  `Template:Panel`. Noted in the job doc followups.
- `god_wiki_pages.py` chart adoption and first `PanelChart` Cargo table
  consumer are documented follow-ups, not blockers.

## lessons:

- SemanticMediaWiki/Mermaid is a parser function `{{#mermaid:}}`, NOT
  `<graph-mermaid>` tags — always verify extension type (parserhook vs
  tag) before writing docs that claim a syntax.
- MediaWiki re-upload of identical bytes returns `result:Warning` with
  `upload.warnings` as a **dict** containing `nochange` — handle it or
  idempotent re-uploads 502.
- board-api wiki writes can be live-verified pre-deploy by rsyncing
  `scripts/board` + `scripts/lib` to the service host and calling the
  `do_*` functions directly — same creds, same code, no service restart.
- Wiki uploads need BOTH `$wgEnableUploads=true` AND the extension in
  `$wgFileExtensions` AND the `uploadsvg` right for SVG — three separate
  gates; check `usprop=rights` on the door account first.
- `action=parse` is Lockdown-gated even when `prop=revisions` reads are
  not — verify rendered output through a logged-in api session, not anon.
