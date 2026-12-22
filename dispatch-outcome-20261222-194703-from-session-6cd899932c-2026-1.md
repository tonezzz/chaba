# Dispatch outcome — ada-memory-read-path-payload-budget-dist-08438c

MEM-3002 voice read-path payload budget. Attempt 2 on con01 (attempt 1
on tony-omen died in 7s before doing any work — infra failure, nothing
lost). Item 1 (aggregate result budget, ada-voice 2757cb51) was already
on main from a prior session; this run implemented items 2–4 plus the
chaba-side compile job.

## What changed

**ada-voice** — branch `dispatch/20261222-194703-from-session-6cd899932c-2026-1`,
commit `0258081`, pushed to `github.com/tonezzz/ada-voice` (merge-sweep
reconciles to main; deploy via deploy-ada.sh is a separate window):

- `backend/memory_ops.py` — `memory_meta()` stamps `meta.abstract`
  (~200 chars, `ADA_MEMORY_ABSTRACT_CHARS`, sentence-boundary cut) on
  every write; `_doc_to_hit` surfaces `abstract` and flags
  `digest`/`digest_of` on `kind=digest` or `digest-*` keys;
  `ADA_DIGEST_SORT_BOOST` (1.2) ordering-only boost in both the
  bank=all merge sort and the single-bank sort.
- `backend/tool_runner/memory.py` — `_session_hits` marks session-scope
  digest docs; **the final cross-scope `hits.sort` now applies the same
  boost** — this was the real ordering surface; the memory_ops boost
  alone was flattened here (found via failing ordering test).
- `backend/tool_runner/cms.py` — cms_read list/search return slim
  discovery rows under `ADA_CMS_LIST_MAX_CHARS=8000`
  (`_budget_list_rows`: tail summaries shrink to 80 chars, then tail
  rows drop; `list_budget` meta only when it changed something).
  action='get' still returns the full page.
- `backend/tool_runner/__init__.py` — `_usage_hint` skips the ~1KB
  tool_guide entry on completed-but-degraded `ada_memory_search`
  results that carry hits; schema/arg errors still get the hint.
- tests + bench `doc_to_hit` mirror updated; 430 tests pass, tool-lint
  clean.

**chaba** (this dispatch branch):

- `scripts/ada/bank-digest.py` (new) — nightly compile of rolling
  `digest-<target>-<ISOweek>` docs (`kind=digest`, `digest_of`,
  `source_keys`, `abstract`) into every `ada-ha-recall-summary-<instance>`
  collection (ops plane, `digest_of=sessions`) and
  `ada-ha-bank-general` (leader plane, `digest_of=general`); regenerates
  only on source-set change or extractive-fallback upgrade; LLM compile
  via `gemini_rest` with extractive fallback; backfills `meta.abstract`
  (300 docs/collection/run).
- `scripts/ada/sync-ada-memory-to-mddb.py` — `Mddb.add` gains `lang=`
  (upsert key is collection+key+lang; hardcoded "en" would fork docs).
- `docs/ssot/infrastructure/ssot.jobs.yml` — `ada-memory-bank-digest`
  nightly 04:15 tony_omen (after ada-memory-rollup 03:45); rendered
  units committed under `systemd/generated/tony_omen/`.
- `docs/ssot/apps/ssot.apps.ada-memory-schema.yml` — meta_schema.fields
  += `abstract`, `digest_of`, `period`, `source_keys`, `generated_at`;
  kind enum += `digest`. Required — `memory_meta()` now writes
  `abstract` on every remember(); without it `_warn_unknown_meta` fires
  on every write.
- Job doc: `docs/ssot/jobs/voice/2026-12-22-ada-memory-payload-budget-distill.yml`.

## Measured before/after (live MDDB, con01, 2026-12-22)

- `cms_read list` limit=50 (147 pages): **25,812 → 8,159 chars**
  (31 rows shown, `list_budget={max_chars:8000, summaries_trimmed:7,
  rows_dropped:19}`).
- `cms_read search` 'report': 4,485 chars / 16 rows.
- `ada_memory_search bank=all` limit=15:
  - "remember": 10,166 → 7,619 chars (content_trimmed:2)
  - "project status update": 15,568 → 7,857 chars
    (content_trimmed:7, hits_dropped:1)
- limit=8 typical queries sit at 5.1–6.8KB — the aggregate budget is the
  ceiling; it fires exactly when hits would exceed ~8KB.

## Digest tier — live evidence

Seed run from con01 (extractive fallback — no Gemini key in that env):

- `ada-ha-bank-general/digest-general-2026W52` — 124 sources, verified
  via `/v1/get` (kind=digest, digest_of=general, status=active).
- `ada-ha-recall-summary-{tony,michael,kk}/digest-sessions-2026W52` —
  150/32/78 sources.
- 60 abstract backfills verified per collection (tony sessions +
  general); remaining backfill continues at 300/collection/nightly.
- Live `bank=all` searches surfaced `digest-general-2026W52` as a hit
  for "traffic camera", "weekly plan", "project status update".
- tony_omen's first scheduled run LLM-compiles (env_file carries the
  key) and self-heals the extractive seeds via `digest_needed()`.

## Verification

- `pytest tests/test_tool_runner.py tests/test_memory_banks.py
  tests/test_dead_turn.py tests/test_alias_hit_report.py` — 430 passed,
  1 deselected.
- `scripts/tool-lint.py` — clean.
- Pre-existing failure on origin/main (NOT this change, fails on clean
  stash): `MemoryMergeAliasTests::test_canonical_search_scope_rejects_unknown`
  expects SchemaError, gets ValueError.
- Env note: this venv lacked Pillow/numpy — installed to run the suite.
- `render-jobs.py --host tony_omen --ids ada-memory-bank-digest` wrote
  both units; YAML parses clean.

## Pending (not this dispatch's to finish)

- merge-sweep merges the ada-voice dispatch branch → main; deploy via
  `deploy-ada.sh` is a separate window.
- `ada-memory-bank-digest.timer` install on tony_omen via the jobs
  pipeline — declared-but-uninstalled until then
  (jobs-render-drift.py will flag; per job-card rules the card stays in
  review until the timer is active + first run rc=0).
- The "~500 chars injected conversation context" observation from the
  session was provider-side context injection — out of scope of the
  four proposal items; untouched.

spec_coverage:
  - item: "1. Total voice-surface result budget ~6-8KB aggregate —
    truncate lowest-score hits first, always keep doc keys"
    status: done
    note: "ada-voice 2757cb51 (prior session, on main) + verified live:
    15.5KB→7.9KB on bank=all limit=15; keys survive trimming."
  - item: "2. Per-doc abstract meta (~200 chars) written at index time;
    search returns abstract+key+score, full content on explicit fetch"
    status: done
    note: "memory_meta() stamps abstract; _doc_to_hit surfaces it; hits
    verified carrying abstract live; backfill job covers old docs
    (300/collection/night, 60 already landed per collection)."
  - item: "3. Distilled tier generalized: rolling digest-<bank>-Www docs
    per bank compiled by scheduled job; retrieval hits digest first"
    status: done
    note: "kind=digest docs flagged+boosted in all scopes; compile job
    scripts/ada/bank-digest.py + ssot.jobs.yml entry (tony_omen 04:15);
    sessions (all 3 prod instances) + general seeded and surfacing in
    live searches. Other banks can be added via --bank."
  - item: "4. Trim duplicate usage instruction from every
    memory_search result (already in tool description)"
    status: done
    note: "_usage_hint skips the ~1KB guide on degraded-but-completed
    searches carrying hits; error paths unchanged."
  - item: "Done-when: voice memory/CMS reads stay under the aggregate
    budget on bank=all and cms list=50"
    status: done
    note: "cms list=50: 25.8KB→8.2KB measured live; bank=all capped at
    ADA_MEMORY_RESULT_MAX_CHARS=8000 with result_budget meta."
  - item: "Done-when: digest tier exists for at least sessions+general
    banks with a compile job"
    status: done
    note: "digest-sessions-2026W52 ×3 instances + digest-general-2026W52
    live in MDDB; nightly ada-memory-bank-digest job declared+rendered
    (install pending via jobs pipeline)."
  - item: "Done-when: measured tool-result sizes before/after in card
    comms"
    status: done
    note: "posted to card comms (see final comment)."

lessons:
  - "tool_runner.ada_memory_search re-sorts merged hits by raw score
    AFTER memory_ops returns — any per-bank ordering change (digest
    boost, rerank) must also land on that final sort or it is silently
    flattened."
  - "normalize_tool_result wraps non-dict returns as {ok,output:...} but
    passes dicts through at top level — changing a tool's return type
    list→dict breaks every caller/test reading result['output']."
  - "MDDB /add upserts on (collection,key,lang) — a meta-only rewrite
    MUST carry the doc's stored lang or it forks a twin doc."
  - "MddbClient() with no base_url auto-routes planes but
    MDDB_BASE_URL defaults to 127.0.0.1:11023 — off-host measurement
    scripts must set MDDB_BASE_URL to the tailnet leader URL."
  - "extractive-fallback artifacts need a self-heal marker (content
    prefix check in the needed() gate) or they persist forever once the
    real compiler becomes available."
