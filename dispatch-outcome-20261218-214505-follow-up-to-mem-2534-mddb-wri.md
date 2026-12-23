# Dispatch outcome — ops-ssot-sync-scope-fix (follow-up to MEM-2534)

## What changed

`scripts/sync-ssot-to-mddb.py` (commit 161bf75c08b on
`dispatch/20261218-214505-follow-up-to-mem-2534-mddb-wri`):

1. **Scope exclusion (fix a).** `EXCLUDE_PREFIXES = ("kanban/cards/",
   "kanban/card-archive/")` — 3,411 of 10,865 `docs/ssot/**/*.yml` files
   are card substrate. Verified before excluding: cards already have
   three retrieval surfaces — board2/board-api (interactive board),
   `scripts/ada/kanban-cms.py` → `ada-cms-pages` `dev-kanban` page
   (rendered, searchable), and `scripts/search/fanout.py` `board` lane
   (grep over card YAML). `docs/ssot/kanban/ssot.kanban.yml` (the real
   SSOT doc) still syncs.
2. **Timeouts + retry reduction.** `/v1/add` previously had **no
   timeout at all** — that, combined with `Retry(total=5)` allowing
   POST retries, is what let one run wedge for 38h on 2026-12-15. Now
   `timeout=(10,120)` on both `/add` calls (file docs + glossary) and
   `Retry(total=3, backoff_factor=1.0)`.
3. **Circuit breaker (fix b).** After
   `SSOT_SYNC_MAX_CONSECUTIVE_FAILURES` (default 10) consecutive
   `sync_file` failures the run aborts with exit 2 — progress is
   durable via md5 dedup, next run resumes. `docs/ssot/focus-inbox/`
   (5,834 files, ~200 touches/3d) stays in scope — documented as the
   next-largest volatile set if storms recur.
4. **Batching/skip-by-revision (fix c).** Not implemented — MDDB
   `/v1/add` is per-doc only and content_md5 dedup already collapses
   unchanged docs; shrinking the volatile set was the real fix.

Trail doc: `docs/ssot/jobs/mddb/2026-12-18-ssot-sync-scope-circuit-breaker.yml`.

## Verification

- Fixture run: exclusion counted correctly (2 card files skipped),
  breaker tripped at threshold 2 with rc=2.
- Live run against MDDB `100.102.134.91:11027` from this worktree:
  first ~1,121 docs → 175 adds / 946 unchanged-skips / **0 failures**,
  ~12 adds/min during catch-up of recently-changed `jobs/*.yml` docs
  (~4x below storm peak, no retry amplification). Run continued in
  background at ~15% (~1.5h total for 7,454 files); partial progress is
  durable — remaining docs sync on the next daily run regardless.

## NOT done — requires post-merge ops step

The card spec's "re-enable ssot-mddb-sync.timer on tony-omen + manual
run" is **blocked until this branch merges** — tony-omen's exec
checkout still has the old script, and re-enabling now would resume
the storm. After merge + `chaba-repo-sync.timer` picks it up:

```
ansible-playbook ansible/playbooks/unit-lifecycle.yml \
  -e unit_name=ssot-mddb-sync.timer -e unit_scope=user \
  -e unit_state=started -e unit_enabled=enabled \
  -e unit_lifecycle_apply=true --limit tony-omen
```

Also note: stale card docs already inside MDDB `infrastructure-ssot`
(keys `kanban-cards-*`, `kanban-card-archive-*`) are not deleted — no
delete path exists; they just stop updating. One-off `/v1/delete` sweep
if they become search noise.

lessons:
- sync-ssot-to-mddb.py /v1/add had NO timeout — that plus Retry(total=5) on POST is what wedged a run for 38h, not just the retry count.
- Card substrate (kanban/cards + card-archive) already has 3 search surfaces (board2, kanban-cms dev-kanban page, fanout board lane) — don't re-sync it into MDDB.
- focus-inbox/ is 5,834 files and the next-biggest volatile SSOT set (~200 touches/3d); still in sync scope, revisit if storms recur.
