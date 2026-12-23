# Dispatch outcome — yomi-thai-search-verification (attempt 2)

## What was found

The card's open question was already answered by a prior run on
2026-12-14 (card comms): the yomi MCP `search_messages` path IS degraded
for Thai. `~/.local/share/yomi/search-index.db` `messages_fts` is plain
`FTS5(search_text)` with the default `unicode61` tokenizer — Thai has no
spaces, so each space-delimited run is one token and `MATCH` misses Thai
substrings entirely. Verified live: `search_messages 'แม็ก'` returned
`mode:semantic` with the keyword leg contributing zero hits; the actual
message (Windsurf ผีทะเล, msgId 624656526925365727) was absent, while a
`LIKE` probe finds it. `fanout.py src_yomi` already works around this
with a LIKE scan (~4.5k rows, trivial). The index/search code lives in
the yomi MCPB repo (`~/.yomi` on tony-dell), not in chaba, so the
tokenizer fix cannot be done from a chaba dispatch worktree.

The previous attempt's exit=1 was an infrastructure crash (~4s wall,
no task output) — not a task failure; nothing needed "fixing" beyond
re-running.

## What changed (commit 82d569228c5 on dispatch branch)

- `docs/kb/line-yomi.md` — new "Known limitation — Thai keyword
  search" section documenting the unicode61/Thai degradation, the LIKE
  workaround, and where the durable fix lives.
- `docs/ssot/jobs/yomi/2026-12-19-thai-search-verification.yml` —
  durable job trail: findings, evidence, decision options.

## Decision raised (board request on the card)

Tony was asked how to proceed with the durable fix:

1. ★ Card a yomi-repo fix — rebuild `messages_fts` with a
   trigram/bigram-capable tokenizer + LIKE fallback for <3-char terms
   (recommended; fixes all MCP consumers incl. Ada).
2. Document-only — keep the LIKE/fanout workaround, accept degraded MCP
   Thai keyword search.
3. Upstream patch — contribute the fix to the upstream yomi project.

## How to verify

- Card comms + request: `GET https://idc03.taila0626a.ts.net:10000/cards`
  → `yomi-thai-search-verification`.
- Index note: `docs/ssot/infrastructure/ssot.search-indexes.yml`
  → `yomi-line-index` (NOTE already present).
- LIKE ground truth: `fanout.py src_yomi` probe for a Thai term returns
  hits that `MATCH` misses.

lessons:
- Dispatch exit=1 in ~4s with tiny CPU/mem footprint is an infra crash,
  not a task failure — check card comms for prior-run evidence before
  re-doing verification work.
- yomi's search-index.db schema/FTS code is NOT in the chaba repo; chaba
  only documents it (ssot.search-indexes.yml) and works around it
  (fanout.py src_yomi LIKE). Cross-repo fixes need their own card.
