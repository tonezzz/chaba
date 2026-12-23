# Dispatch outcome — wiki-page-write-readback-verification (OPS-2450)

## What changed

Audit found exactly two MediaWiki write surfaces, both inside board-api —
no agent holds wiki creds, so enforcing at these two points covers every
caller (wiki-support-pages.py, wiki-infra-hosts.py, lessons-due.py,
wiki-market-news-digest.py, wiki-report-migrate.py, ad-hoc agents):

1. **`scripts/board/publication.py`** — new standard helper
   `verify_wiki_readback(api_call, title|revid, markers, expect_text)` +
   `WikiReadbackError(DeliveryError)`. It re-fetches the revision through
   the caller's own API callable (same authenticated session), pinned by
   `newrevid` when present, and hard-fails on: missing page/revision,
   size<=0 or blank wikitext, missing marker substring, or stored
   wikitext != submitted (trailing-whitespace tolerant — MediaWiki stores
   wikitext verbatim). `MediaWikiSink.publish` now runs it after every
   edit — this single insertion covers ALL registered wiki sinks:
   `wiki` (News/), `wiki-private` (PrivateNews:), `wiki-education`
   (Education: lessons), and **`wiki-reports` (Reports: — the high-value
   report write path** used by `scripts/wiki-report-migrate.py` and
   `/publish sinks=["wiki-reports"]`). Marker = event_id, embedded in
   every sink template. Receipt gains a `readback{title,pageid,revid,
   size}` block; failure -> DeliveryError -> failed receipt -> outbox
   retry/dead-letter (the loud path).

2. **`scripts/board/board-api.py` `do_wiki_page`** — the guarded
   `/wiki/page` door now validates an optional `markers[]` body field
   (<=20 non-empty strings <=300 chars, checked BEFORE the write) and
   runs the same readback post-edit on the login opener; failure ->
   `UpstreamError` (502). Response gains the same `readback` block.

3. **`scripts/ada/wiki-market-news-digest.py`** — desk-rollup
   `/wiki/page` POST now passes markers
   `["= Markets =", "Category:News/Desks/Markets"]` (first caller to use
   the new field).

## Audit notes (documented, not changed)

- `scripts/wiki/wiki-talk-watch.py` — appends talk-page sections via
  `action=edit&section=/appendtext`, not full-page replacement; edit
  errors already surface. Out of scope, noted in runbook.
- `scripts/wiki/wiki-ftp.py` — FTP file pushes, not page writes.
- `experiments/trading-strategy-eval/wiki_benchmark_refresh.py` — the
  script whose writes caused the incident already had caller-side
  readback + last-good snapshots; the new door/sink check is the floor
  for every OTHER writer.
- `/wiki/news-review`, `/wiki/news-diagnose`, `/wiki/extension` are
  read-only or Springboard-mediated — no direct page writes.

## Done-when check

- Standard verification helper on the guarded path: `pub.verify_wiki_readback` used by both `do_wiki_page` and `MediaWikiSink.publish`. ✔
- High-value report write path uses it: `wiki-reports` sink (Reports:) via `/publish` — plus `wiki-education` and news sinks. ✔
- Incident documented as regression tests + runbook:
  `tests/board/test_publication.py` (4 new OPS-2450 tests: blank
  readback sink+door, divergent/markerless readback, markers
  validation), `docs/kb/wiki-write-readback.md`,
  `docs/kb/board-api-write-door.md` `/wiki/page` notes,
  `docs/ssot/jobs/board/2026-12-19-wiki-write-readback-verification.yml`. ✔

## Verification

- `pytest tests/board/test_publication.py` — **99 passed**.
- Full `tests/` suite — 4003 passed; 23 failures ALL pre-existing
  environmental issues unrelated to this diff (live fleet devin
  rate-limit hold breaking dispatch-lane tests, embed-pool live state,
  one ssot inventory drift). None touch wiki/publication code.
- `python3 -m py_compile` clean on all touched .py files; jobs yml parses.

## Deploy note

board-api runs on idc03 from the served checkout — the change goes live
on the next repo-sync/pull there; no unit changes needed. Adds ONE extra
api.php query per wiki write.

lessons:
- Test fakes that return a canned `{"edit": ...}` for ANY unmatched params silently break when a new post-write query is added — branch fakes on `rvprop` containing 'size' (readback) vs plain 'content' (pre-write fetches like the lesson meta-merge).
- `calls[-1]` assertions in sink tests assumed edit was the last API call; a post-write readback makes it a query — select the edit call by `action=="edit"` instead.
- MediaWiki `prop=revisions` accepts `revids=` (mutually exclusive with titles) — pinning readback to `newrevid` avoids racing a concurrent editor.
- The fleet devin rate-limit hold is live host state that flakes ~19 dispatch-lane tests on tony-dell — unrelated failures, check the error text before assuming your diff broke something.
