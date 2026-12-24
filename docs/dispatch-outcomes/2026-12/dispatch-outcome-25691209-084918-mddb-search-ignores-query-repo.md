# Dispatch outcome — mddb-search-query-param-ignored

## What was wrong

MDDB `POST /v1/search` is a filter/list endpoint — it ignores `query`
(and `q`/`search`/`text`/`filter_meta`/`meta_filter`). Any caller that
passed a non-empty `query` expecting relevance got arbitrary docs.
Semantic matching lives at `POST /v1/vector-search`
(`{collection, query, topK, includeContent, filterMeta}` →
`{results:[{document, score, rank}]}`). Verified live on
`http://100.102.134.91:11027/v1` (ada-cms-pages): "gold strategy
knowledge hub" ranks `gold-strategy` #1 at score 0.66. Note: `limit` is
NOT honored by vector-search (limit:3 returned 5 hits) — `topK` is the
working param; all callers slice client-side anyway.

## What changed (commit b6e0ce62c32 on dispatch/25691209-084918-mddb-search-ignores-query-repo)

Every caller that passed a non-empty `query` to `/v1/search`:

- `scripts/board/board-api.py` — `report_search()` (the `/report`
  mode=search door) now posts to `vector-search` with `topK`, unwraps
  `results[].document`, and returns `score` alongside slug/title/
  updated. Verified live: query "gold strategy knowledge hub" returns
  gold-strategy first.
- `scripts/devnest/info_find.py` — `ad_mddb()` per-collection probe now
  uses `/v1/vector-search` (`topK`, `includeContent`) and unwraps
  `document`/`score`.
- `scripts/report-system.py` — `publish_cms_page()` fetched the known
  `CMS_SLUG` key via `/v1/search?query=CMS_SLUG` (worked only by luck of
  list ordering); now uses `POST /v1/get {collection,key,lang}`.
- `scripts/audits/mddb-audit.mjs` — `probeSearch` claimed to cover the
  embed path but hit `/v1/search`, which never embeds; now probes
  `/v1/vector-search` on both planes.
- `ansible/files/antigravity/agy-readonly/server.py` — agent-facing
  `mddb_search` tool now calls vector-search (there is no keyword
  endpoint; description updated), and `mddb_vector_search` now correctly
  unwraps `results[].document` (it previously read `content`/`score` at
  the result level and always returned empty bodies).
- `scripts/bench-kb-search.py` — benchmark script pointed at
  `/v1/search`; now `/v1/vector-search` + `topK` + document unwrap.

Docs corrected: `docs/kb/ada-recall-architecture.md` (was labeled
"/v1/search (keyword)"), `docs/kb/mddb-user-guide-interfaces.md` (added
explicit /v1/search caveat + /v1/get pointer).

Callers audited and left alone (they pass `query:""` or use
filterMeta/filter — correct usage): jobruns.py, cms_index.py,
sync-kb-to-mddb.py, sync-docs-to-mddb.py, cms-regen-sweep.py,
nest-overview.py, kanban-brief.py, tony-ideas-update.py, line-digest.py,
flood-news-update.py, report-distill.py, timer-timeline-update.py,
market-report-update.py, starboard-tracker-update.py,
cached-videos-update.py, transcript-archive.py, memory-distill.py,
key-watch.py, host_status.py, kk_mac_admission.py, mddb_probe.py,
webgpu-mddb-job.py, mddb-embed-backfill.py, bge-hybrid-recall.py,
doc_archive.py, bench-recall.py, mcp_debug/ssot.py, search/fanout.py
(`/cross-search`), ops-digest.py.

## Verification

- `python3 scripts/board/board-api.py --selftest` → `selftest ok`
- `pytest tests/devnest/test_info_find.py tests/test_info_find_benchmark.py`
  → 27 passed
- Live probe of the new report_search payload shape against :11027 —
  relevant ranked results with scores.
- `node --check scripts/audits/mddb-audit.mjs` clean; `ast.parse` on all
  edited Python files clean.

## Notes / follow-ups

- `report_search` now returns an extra `score` field per candidate —
  additive, consumers unaffected.
- vector-search returns both `en` and `th` lang variants of the same
  slug as separate hits (gold-strategy appears twice) — pre-existing
  store behavior, callers may want to dedupe by slug if it matters.
- agy-readonly server.py is ansible-managed; the fix lands on next
  playbook run, not live.

lessons:
- `/v1/vector-search` honors `topK`, NOT `limit` — limit:3 silently
  returned 5 hits in testing; the card brief's `{collection,query,limit}`
  example was misleading.
- `/v1/search` ignores `query` entirely — grep for `"query":` non-empty
  near `/search`/`/v1/search` posts to find broken callers; `query:""`
  listing callers are fine.
- `/v1/get {collection,key,lang}` returns the doc dict directly (not
  wrapped) and is the right fetch for a known key.
- vector-search `results[]` items wrap the doc under `document`; `meta`
  values are single-element lists; `contentMd` is empty unless
  `includeContent: true`.
