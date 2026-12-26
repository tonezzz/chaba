# Dispatch outcome — cms-to-wiki-human-content-migration (attempt 2)

## What happened

Attempt 1 (tony-omen, 10:29–12:47) resolved the namespace blocker
(KB: = ns 3014/3015, /wiki/page door allowlisted), wrote
`scripts/wiki-kb-migrate.py`, and applied all 866 content pages before
the runner went unreachable mid-run. Its worktree was never pushed, but
the host came back — I recovered `scripts/wiki-kb-migrate.py`,
`.wiki-kb-migrate-state.json` (the resume ledger), and the jobs doc
from `tony-omen:~/CascadeProjects/dispatch-wt-20261219-102946-*/` via
scp into this worktree.

## What I did this run

1. Recovered attempt-1 artifacts from tony-omen (script + state + jobs yml).
2. `--apply` final pass: wrote the 8 remaining pages (7 family
   `KB:<Family>/Index` + `KB:Index`); 866 docs skipped as already-applied.
   Result: `8 written, 866 already-applied, 0 failed, 0 stamp failures`.
3. `--restamp`: re-stamped CMS meta for keys that lost stamps to mddb
   restarts — `240 stamped, 626 already stamped, 0 failed`.
4. Verified:
   - MediaWiki allpages ns=3014: **875 titles** = 874 migrated + 1
     pre-existing `KB:Development/ latency-probe` (registration test page).
   - Per-family counts match the plan exactly (Operations 295,
     Features 174, System 31, Development 29, Documents 275,
     Research 43, Bench 19 docs + 8 index pages).
   - Every write passed the /wiki/page door's server-side OPS-2450
     readback (delivered only on full-text match).
   - Spot `/v1/get` on documents/kb-system/ada-cms-pages sources shows
     `meta.wiki_title` + `migrated_at=2026-12-19`.
   - KB ns is Lockdown read+edit `[inhouse, sysop]` — anonymous can
     list titles but not read content; as designed.
5. Committed: `scripts/wiki-kb-migrate.py`,
   `docs/ssot/jobs/cms/2026-12-19-cms-to-wiki-batch2-human-content.yml`
   (status: done, full audit trail), and
   `2026-12-19-cms-to-wiki-batch2-inventory.jsonl` (874-row
   inventory→namespace mapping, the DONE-WHEN "inventory mapped"
   artifact).

## Result

DONE. All spec families migrated, indexes exist, sources marked in CMS.
CMS docs stay live as the agent-retrieval store (dual-surface); the wiki
is the canonical human-review surface per
`wiki-canonical-review-surface`.

## How to verify

- `api.php?action=query&list=allpages&apnamespace=3014` → 875 titles.
- `docs/ssot/jobs/cms/2026-12-19-cms-to-wiki-batch2-inventory.jsonl`.
- `python3 scripts/wiki-kb-migrate.py` (dry-run) → 874 pages planned.
- CMS: `GET /v1/get {collection, key, lang}` → `meta.wiki_title`.

## Notes / leftovers

- `.wiki-kb-migrate-state.json` left untracked (runtime resume ledger).
- `documents/*` are Drive-archive manifest stubs — wiki pages carry the
  manifest + links, not PDF bytes (by design, noted in jobs doc).
- Live counts vs spec estimates: Research 43 (spec ~47), Bench 19
  (spec ~21) after documented telemetry exclusions.

lessons:
- A dead runner's worktree is recoverable: tony-omen came back and `scp` of the untracked script+state resumed a 2h migration with zero rework — check the origin host before rewriting.
- `/v1/update` meta is REPLACED wholesale and mddb restarts drop stamps — the `--restamp` mode (GET meta → merge → PATCH only when wiki_title absent) recovered 240 lost stamps idempotently.
- Index/family pages have no source key so they re-write every `--apply` run — harmless (idempotent) but means "todo" never reaches zero; judge completion by content-doc state coverage, not the skip count.
- YAML job docs: a title ending in `KB:` needs quoting — the pre-commit SSOT validator caught it.
