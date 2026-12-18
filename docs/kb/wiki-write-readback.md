# Wiki write readback verification (OPS-2450)

**Status:** enforced in code (card `wiki-page-write-readback-verification`,
2026-12-19). Applies to every MediaWiki write path that goes through
board-api.

## Why this exists

On 2026-12-14 the master page
`Reports:Trading-Strategy-Evaluation-Program` (pageid 519) was blanked
**three times** — revids 1650, 1658, 1664 — by writes whose API response
said `edit: Success`. Each time the page was restored from the last
non-empty revid (1643 → 1653 → 1660). A bare write-success response is
NOT evidence the page landed: agents composing large full-page
replacements from a failed/empty fetch produced empty wikitext, and the
door accepted it.

## The rule

**Every wiki write must be verified by readback.** After `action=edit`
reports Success/Nochange, fetch the revision back through the same
authenticated session and require:

1. the page/revision exists,
2. `size > 0` and the wikitext is non-blank,
3. expected markers are present (caller-supplied substrings), and
4. the stored wikitext matches what was submitted (trailing whitespace
   aside — MediaWiki stores wikitext verbatim, so divergence means the
   write did not land as sent).

Any failure is loud: the door returns 502 (`UpstreamError`), the publish
sinks raise `WikiReadbackError` → the sink receipt is `failed` and the
event goes to the outbox for retry/dead-letter. "Delivered" is only
claimed after the readback passes.

## Where it is enforced

- `pub.verify_wiki_readback(api_call, title|revid, markers, expect_text)`
  — `scripts/board/publication.py`. The single standard helper; pass the
  sink/door's own API callable so the readback rides the same session.
- `MediaWikiSink.publish` — covers ALL wiki sinks registered by
  `_pub_sinks`: `wiki` (News/), `wiki-private` (PrivateNews:),
  `wiki-education` (Education: lessons), `wiki-reports` (Reports: — the
  member report write path used by `wiki-report-migrate.py` and
  `/publish sinks=["wiki-reports"]`). Marker = the event_id, which every
  sink template embeds.
- `do_wiki_page` (`POST /wiki/page`) — the guarded raw-write door used by
  `wiki-support-pages.py`, `wiki-infra-hosts.py`, `lessons-due.py`,
  `wiki-market-news-digest.py` and ad-hoc agents. Always verifies
  size>0 + full-text match; callers may pass `markers: ["...", ...]`
  (≤20 strings, ≤300 chars) for extra assertions — see
  `scripts/ada/wiki-market-news-digest.py` `publish_desk_index` for the
  pattern.

## What is NOT covered

- `scripts/wiki/wiki-talk-watch.py` — appends talk-page sections via
  `action=edit&section=`/`appendtext` (not full-page replacement); a
  failed append surfaces as an edit error, and talk pages are
  conversational, not curated content. Revisit if talk writes ever
  become load-bearing.
- `scripts/wiki/wiki-ftp.py` — FTP file pushes (LocalSettings etc.), not
  page writes.
- Direct `api.php` writes that bypass board-api — none should exist;
  the door is the write path (see `board-api-write-door.md`).

## Caller-side belt (already shipped)

`experiments/trading-strategy-eval/wiki_benchmark_refresh.py` keeps its
own deeper verification (`verify_readback` + per-page last-good
snapshots in `~/.local/state/god-benchmark-wiki-refresh/last-good/`) —
the door-level check is the floor, not a replacement. If the fetched
page is empty it splices onto the last verified snapshot and rewrites.

## Regression tests

`tests/board/test_publication.py`:

- `test_mediawiki_sink_blank_readback_fails_write` — edit Success +
  empty stored revision → `WikiReadbackError`.
- `test_mediawiki_sink_markerless_readback_fails_write` — divergent
  stored content → `WikiReadbackError`.
- `test_wiki_page_blank_readback_fails` — door returns `UpstreamError`.
- `test_wiki_page_markers_verified` — markers pass/fail + markers
  payload validation.

If MediaWiki ever legitimately alters submitted wikitext (it does not
today), relax `expect_text` in `verify_wiki_readback` — do NOT remove
the size>0/marker checks.
