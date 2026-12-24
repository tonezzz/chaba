# Dispatch outcome — recall-canary-chronic-misses-202612

Date: 2026-12-13 · Host: tony-macbook · Branch: `dispatch/20261213-163339-recall-canary-4-12-chronic-mis`
Commit: `93111ae0e8d` (2 files, +127/-2 — not pushed)

## Result

**12/12 canaries PASS (100%)** — verified by a full live re-run of
`scripts/ada/recall-canary.py` against the real MDDB banks (leader :11023,
ops :11025, CMS content :11027). The weekly 8/12 was NOT threshold drift;
each miss had a distinct, diagnosable root cause. Three needed live repairs,
one needed a case retune.

## Per-miss diagnosis and fix

1. **mouse-stuttering-fix** — doc `tony-projects/tony-omen-mouse-stuttering`
   existed (status=active, content intact) but its vector was missing/stale:
   today's vault-sync rewrite landed in a degraded embed-pool window and the
   embed job was dropped. Non-force `/v1/vector-reindex` skips docs whose
   content-hash matches, so the cheap path can never see this class of miss.
   **Fix:** FORCE reindex of `ada-ha-bank-projects-tony` (job
   `reindex_55a0041d6d7e0234` — 154 embedded, 9 chunk 504-failures during
   pool flaps; non-force skips them because content-hash is recorded — minor
   residual, heals on a future force pass or content change). Verified: doc
   now ranks #1 at 0.703.

2. **anker-737-power-bank** — the two `check/*-anker-737-power-bank` docs are
   meta-only stubs: `contentMd` empty, so they can never embed — vector
   embeddings are content-derived. Collection-wide: exactly 13/49 docs
   empty-content AND 13/49 unembedded (perfect correlation): 11 early
   `check/*` docs (2026-09-21..24 writer) plus `criteria/alternatives` +
   `criteria/shop-rating` seeder originals. This meant "didn't I check this
   before?" recall was broken for every September purchase check.
   **Fix (live on :11023, revision history preserved):**
   `seed-purchase-criteria.py --force` for canonical criteria text, plus a
   faithful meta→contentMd backfill for the 11 check docs (verdict/mode/
   checked_by/date verbatim from doc meta, backfill note, no invented facts).
   Bank now 49/49 embedded; anker query returns both docs at 0.677.

3. **restart-devin-desktop-after-crash** — `devin-kb` collection is 9 docs,
   **0 embedded, by design**: all meta-only stubs with `search_mode=keyword`,
   stamped by the 2026-11-25 embed-coverage-gap dispatch with Tony's approved
   answer (pointer docs; content lives in git repos). The canary demanded
   vector recall from a surface that was intentionally removed — a bad case,
   not bank drift.
   **Fix:** retuned `scripts/ada/recall-canary.yml` — banks `[devin-kb]` →
   `[devin]`, expect_key → expect_text `"devin desktop"` (raw transcripts for
   the crash sessions are status=superseded/filtered, but active session
   digests like `devin-session/flying-galliform` carry the knowledge at
   ~0.69; "devin desktop crash" as an exact phrase does NOT appear in any
   active doc — the digest says "Devin desktop on tony-dell crashed").

4. **backup-operations-runbook** — `runbooks/backup-system-operations.md`
   exists in `chaba-docs` (:11027) with 11.4KB real content, no
   `search_mode=keyword` stamp, counted in `embedded_documents=25` — but did
   not surface during the degraded window while only ~10/25 content docs
   returned at all. By the verification run it surfaced at 0.71 as the top
   hit: the vector materialized as the saturated CMS embed queue (pinned
   4000/4000, dropped=13, flapping since 2026-12-08) drained pending jobs.
   Self-healed; no case change.

## Changed files

- `scripts/ada/recall-canary.yml` — retargeted the devin-desktop-crash case
  (`banks: [devin]`, `expect_text: "devin desktop"`) with a comment citing
  the keyword-only decision.
- `docs/ssot/jobs/mddb/2026-12-13-recall-canary-chronic-misses.yml` — full
  job trail: per-miss evidence, live repairs applied, verification, systemic
  notes.

## Verification

```
ADA_MEMORY_BANKS_FILE=/tmp/memory-banks.json \
  python3 scripts/ada/recall-canary.py --json /tmp/canary-result.json
# -> 12/12 PASS (100%), zero ops-events emitted
```

Note: `~/.config/ada/memory-banks.json` does not exist on tony-macbook, so I
rendered one from `docs/ssot/apps/ssot.apps.ada-memory-banks.yml` and passed
it via `ADA_MEMORY_BANKS_FILE`. On idc03 the real rendered file resolves
`devin` → `ada-ha-bank-devin-tony` identically (two other canary cases
already use `banks: [devin]` and pass), so the next weekly
`ada-recall-canary.timer` run there should also go 12/12.

## Systemic follow-ups (not done — flagged in job record)

- **CMS-plane embed queue saturation is chronic** (4000/4000 pinned, drops
  climbing, flapping since 2026-12-08). embed-pool-shim :11436 had only
  1/1 primary + 1/5 defer upstreams alive during the window and 504'd
  intermittently — this caused the 9 failed chunks in the projects-tony
  force reindex and delayed chaba-docs embeds. Same class as the 2026-10-05
  and 2026-11-19 incidents; may deserve its own card if not already tracked.
- **Non-force reindex blind spot:** content-hash-match skips a doc even when
  its vector is missing/stale-space, so dropped embeds never self-heal.
  Options recorded in the job file: periodic force pass for small
  kb-*/chaba-* collections, or mddb-side check that hash-skip also verifies
  a live vector exists.

## lessons

- Meta-only MDDB docs (contentMd="") can NEVER produce vectors — check
  contentMd presence before assuming embed/index drift.
- Non-force /v1/vector-reindex skips content-hash-unchanged docs even when
  the vector is missing or stale — a recorded hash does NOT imply a live
  vector; only `--force`/`force:true` heals that class.
- search_mode=keyword stubs are deliberate (Tony-approved 2026-11-25) — a
  canary case expecting vector recall from one is a bad case, not drift;
  retune the case to a bank that actually embeds.
- recall-canary.py needs a rendered memory-banks.json — on hosts without
  ~/.config/ada/memory-banks.json, generate one from
  docs/ssot/apps/ssot.apps.ada-memory-banks.yml and set ADA_MEMORY_BANKS_FILE.
- CMS :11027 embed queue saturates chronically (4000 cap, drops during
  pool flaps) — during a degraded window, absent vector-search hits may be
  queued-not-missing; re-verify after the queue drains before force-fixing.
