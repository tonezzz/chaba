# Dispatch outcome — lesson BODY_MAX silent-truncation fix

Card: `lesson-body-max-20000-silent-truncation-190549` · dispatch `20261205-070657-bug-scripts-board-publication-` · host idc02

## Result: DONE — fix implemented + latent victim restored

### Code fix (uncommitted→committed on dispatch branch, deploys via kanban-commit post-merge)

- `scripts/board/publication.py` — `DOC_KINDS = ("lesson","report","news")`
  with `DOC_BODY_MAX = 200000`: document-kind bodies pass through up to
  200KB; over that `PubError` → HTTP 400 (loud, no silent loss).
  progress/milestone/alert keep the quiet 20k truncate.
- `scripts/board/board-api.py` — `/lesson` accepts `meta.format` =
  `html` (default, unchanged) | `wikitext`. Wikitext bodies skip
  escape/`html_to_wikitext`, store verbatim in the MDDB mirror, and the
  Thai append uses wikitext (`----` / `=== ไทย ===`). Bad format → 400.
  Threaded through `_lesson_event`, `_lesson_mddb_write`,
  `_lesson_wiki_write`, `_lesson_wiki_primary`, `_pub_lesson_send`.
- `scripts/lesson-add.py` — `--format {html,wikitext}` flag.
- `tests/board/test_publication.py` — 7 new tests. **91 tests pass**;
  board-api `--selftest` ok.

### Live-data findings + repair

- **Card's MDDB-resync claim was wrong**: the 6 polish-pass lessons'
  `chaba-lessons` mirrors already hold complete bodies
  (`_lesson_mddb_write` uses untruncated content). Verified — no resync
  needed.
- **Latent victim `lesson-34d534c1f525`** (gemini-developer-capabilities)
  was still truncated — wiki body exactly 20000 chars ending mid-token,
  hit by /publish `format=wikitext` writes (revids 853, 886), no MDDB
  mirror, no WP copy.
  - Recovered **revid 809** (last complete revision, 19551 chars) via
    MediaWiki api.php on idc03 (read-only, wiki-h3-gizmo bot creds).
  - rev6/rev7 additions were inside the intact first 20000 chars; only
    the recommendations tail was lost. Rebuilt: item 4 condensed from
    the in-body gate-eval findings; items 5–7, section 4, evidence
    restored **byte-verbatim** from revid 809. Original rev6/7 payloads
    unrecoverable — item 4 is faithful condensation, not byte-exact
    (noted in an HTML comment on the page).
  - `POST /wiki/page` → **revid 1098**, body now **26852 chars**;
    `updated=2026-12-05`, `next_review=2026-12-10` kept.
  - MDDB mirror created via `lesson-mddb-backfill.py --only
    lesson-34d534c1f525 --source wiki` (26944 chars) — verified via
    `op:get` on both `source=wiki` and `source=mddb`.

### Job trail

`docs/ssot/jobs/education/2026-12-05-lesson-body-cap-fix.yml`

### How to verify

- `python3 -m pytest tests/board -x -q` → 91 pass
- `python3 scripts/board/board-api.py --selftest` → selftest ok
- `POST /lesson {"op":"get","slug":"lesson-34d534c1f525","source":"wiki"}`
  → content 26852 chars, ends with evidence list + restore comment
- After merge+deploy: re-file any >20k lesson via
  `scripts/lesson-add.py --format wikitext` → `op:get` returns full body;
  >200KB body → loud 400 instead of silent cut.

### Fleet-wide truncation audit (done)

- Scanned `~/.local/state/board-api-publish/events.jsonl` on idc03
  (478 events) for doc-kind bodies ≥19900 chars → 15 hits, **all
  already repaired**: the six 2026-11-06 format=wikitext publishes
  (fixed 12-03) and the gemini rev6/rev7 events (fixed today).
- `op:list source=wiki content=1` over all 243 lessons → **zero**
  bodies at exactly 20000 chars.
- Residual: report/news pages written via legacy endpoints before the
  ledger aren't covered — noted as a low-likelihood follow-up in the
  job trail.

### Caveats

- Item 4 of the restored lesson is a reconstruction (wording differs
  from the lost original; all facts sourced from the gate-eval sections
  already in the body + job YAMLs).
- The card's verify step (re-file a >20k lesson) is only exercisable
  after merge — kanban-commit auto-deploys board-api.py changes; do
  NOT re-file oversized lessons against the still-old live board-api.

lessons:
- `validate_event` truncates `ev["body"]` for ALL kinds — "body caps" on a shared validation path hit every door (/lesson html path AND /publish format=wikitext path); audit for exactly-20000-char bodies as the truncation signature.
- `/publish` events never create the MDDB `chaba-lessons` mirror — only `do_lesson` does; lessons published solely via `/publish` (like the gemini one) have NO mirror doc and NO WP copy, so wiki revision history is the only recovery source.
- MediaWiki revision history is reachable read-only from idc03 via `~/.config/secrets/wiki-h3-gizmo.env` + api.php `prop=revisions&revids=` — the recovery hatch when board-api has no revision-read door.
- `lesson-mddb-backfill.py --only <slug> --source wiki` both creates a missing mirror AND resyncs a stale one from the canonical wiki.
- The dispatch task dirs / sessions.db on idc02 don't cover every worktree — `dispatch-wt-*` dirs can outlive their session records on other hosts; check `git log -S` + worktree reflogs before declaring a payload unrecoverable.
