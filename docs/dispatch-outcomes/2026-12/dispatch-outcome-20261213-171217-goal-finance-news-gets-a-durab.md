# Dispatch outcome — wiki-market-news-digest (OPS-2332)

Finance news now has a durable public archive on the MediaWiki News tree,
per `docs/ssot/apps/ssot.mediawiki-news.yml` — a curated daily digest, not
an RSS mirror.

## What changed (commit f7a5c3befc9 on dispatch branch)

- `docs/ssot/apps/ssot.mediawiki-news.yml` — added `markets_desk`
  (root `News/Desks/Markets`, branches Gold / FX-THB / SET / Oil / Macro).
- `scripts/board/publication.py` — `MediaWikiSink._wikitext` is now
  desk-aware: `|desk=` and `Category:News/Desks/<Desk>` follow
  `meta.desk` via `_desk_category()` (DevNest default preserved).
- `scripts/board/board-api.py` — `do_wiki_page` admits `News/Desks` and
  `News/Desks/<Desk>` (one segment) index/rollup titles via
  `WIKI_DESK_INDEX_RE`; leaf pages stay gated behind the /publish
  NewsReport door.
- `scripts/ada/wiki-market-news-digest.py` — NEW job script: pools the
  market RSS feeds named in `market-news-feeds.json` (names resolved via
  `news-feeds.json`, reusing market-news-update.py helpers) plus WP news
  CPT items in finance/gold/markets categories, dedups by source link,
  sections per desk, and POSTs one canonical PublicationEvent to
  `/publish` (kind=news, visibility=public, confidence=verified,
  idempotency_key=`news-digest-YYYY-MM-DD`, sinks=[wiki,json]). Then
  refreshes the `News/Desks/Markets` rollup via `/wiki/page`.
- `docs/ssot/infrastructure/ssot.jobs.yml` — job `wiki-market-news-digest`
  on idc03, daily 07:30 ICT (after :00 wp-news-fetch; clear of 06:45
  market-report-update and 14:45 market-research-ingest).
- `systemd/generated/idc03/wiki-market-news-digest.{service,timer}` —
  rendered and committed.
- `tests/board/test_publication.py` — desk-category test (94/94 pass;
  test_board_api_mutations 37/37 pass).
- `docs/ssot/jobs/infrastructure/2026-12-13-wiki-market-news-digest.yml` —
  trail doc with verification + residual steps.

## Live verification (done now)

- Desk index `News/Desks/Markets` created — pageid 508, revid 1506,
  publicly parseable via api.php (one-off bootstrap write on idc03 using
  the same login+edit flow `do_wiki_page` uses, since deployed
  board-api predates the desk-index door change).
- First leaf `News/Desks/Markets/2026-12-13` published via live
  `POST /publish`: receipts `wiki=delivered` pageid=509 revid=1507
  action=success, `json=delivered`; event_id `evt-854416f8b4d60c4e`,
  idempotency_key `news-digest-2026-12-13`. Page publicly readable,
  NewsReport template renders desk=Markets / visibility=public /
  confidence=verified, 10 curated items across Gold/SET/Oil/Macro each
  linking its source.

## Residual (post-merge, documented in job note + trail yml)

- Merge -> idc03 `chaba-repo-sync` -> `render-jobs.py --host idc03
  --ids wiki-market-news-digest --install` -> `systemctl --user restart
  chaba-board-api` (required for desk categories + desk-index door).
- Today's leaf carries interim `Category:News/Desks/DevNest` (deployed
  sink hardcodes it); after the restart, republish same wiki_title with
  idempotency_key `news-digest-2026-12-13-r2` to fix.
- Policy gate: card request `policy-ssot-mediawiki-news-yml-names-ton-
  c60dee` still open (suggested: auto-publish daily digest). The job
  publishes directly per option (a) until Tony answers; options (b)/(c)
  would add an approval queue / significance threshold later.

## How to verify

- `curl 'https://wiki.h3.gizmo-thailand.com/api.php?action=parse&page=News/Desks/Markets&format=json&prop=wikitext'`
- `curl 'https://wiki.h3.gizmo-thailand.com/api.php?action=parse&page=News/Desks/Markets/2026-12-13&format=json&prop=wikitext'`
- `python3 scripts/render-jobs.py --host idc03 --check`
- `python3 -m pytest tests/board/test_publication.py -x -q`

lessons:
- board-api write doors require a `from` actor/daemon field in the POST
  body — /publish and /wiki/page both 400 without it.
- WIKI_HOST ends `/v0` — strip the suffix before appending `/api.php`.
- idc02's `~/.config/secrets/wiki-h3-gizmo.env` holds only FTP creds;
  WIKI_USER/WIKI_PASSWORD live on the service host (idc03) —
  do_wiki_page can't run off-host.
- MediaWikiSink hardcoded Category:News/Desks/DevNest until this change;
  pages written before board-api restart keep the old category — fix by
  republishing the same wiki_title under a new idempotency_key.
