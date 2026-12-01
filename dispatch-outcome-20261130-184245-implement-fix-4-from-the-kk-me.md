# Dispatch outcome — implement fix #4 (KK lane attribution)

Task: restore KK lane attribution in `scripts/ada/lane-retention.py`
per the KK memory-retrieval RCA (`ranked_fixes[3]`, trail doc
`docs/ssot/jobs/ada/2026-11-30-kk-memory-retrieval-rca.yml` in the RCA
dispatch worktree). Worktree-only scope; no commit/push/deploy.

## Root cause (confirmed from code + live data)

`lane_sids()` (scripts/ada/lane-retention.py) built each lane's
sid→lane map **only** from `meta.session_id` in
`ada-ha-recall-summary-<lane>` + `ada-ha-actions-<lane>`
(`LANES[*].sid_collections`). Two failure modes produced the
"no lane attribution" skips:

1. **Coverage stall**: kk's session-summary feed stopped 2026-10-13
   (kk's last observed activity: LINE journal 2026-10-15,
   ops-events 2026-10-13). kk recall-summary/actions sids = 68,
   all pre-Oct-13.
2. **Transient MDDB outage = false "no coverage"**: the 2026-11-29
   "all 389 skipped" run coincided with a fleet-wide MDDB failure
   (2026-11-25 also uploaded 0 for every lane). `mddb_search()` raised
   per collection → `lane_sids()` returned empty → every file logged
   "no lane attribution". Attribution was never truly broken: the
   healthy 2026-11-30 10:56Z dry-run claimed all 68 kk-covered
   transcripts (`68 -> NLM, 321 skipped` — the skips are other lanes'
   files, correctly skipped in the kk run).
3. Journal fallback is dead for kk: `journalctl -u ada-kk` has **zero**
   `session=` lines in 150d (only ada-ha-tony/ada-ai-kraut emit that
   pattern), so `journal_sids()` cannot cover kk.

## What changed

`scripts/ada/lane-retention.py` (+43/-14):

- `LANES[*].sid_collections` now includes `ada-ha-events-<instance>`
  for every lane (kk → `ada-ha-events-kk`; dev also →
  `ada-ha-events-kk-dev`). Ops-events carry `meta.session_id` written
  at **session runtime** — a producer independent of the
  recall-summary/actions feed, so a summary-feed stall can't zero the
  lane→sid map. Each lane reads only its own collections, so no lane
  can claim another lane's sessions (non-kk lanes unaffected).
- `lane_sids()` tracks per-collection failures and logs
  `! lane sid attribution DEGRADED: all N collections failed` when
  every lookup fails — a total MDDB outage can no longer masquerade
  as "no coverage" (the false signal behind the 2026-11-29 scare).
- Module docstring + LANES comment updated to document ops-events as
  the durable sid source and journald as the sparse bonus.

`tests/ada/test_lane_retention.py` (+108): new `TestLaneSids` class —
6 tests: every lane reads its events collection; kk events sid lands
in the sid map; end-to-end `archive_transcripts` claims an
events-only sid while unattributed files stay local; other lanes'
collections never leak into a lane's queries; all-fail → DEGRADED
warning; partial-fail keeps surviving sids.

Trail doc: `docs/ssot/jobs/ada/2026-11-30-lane-retention-kk-attribution.yml`.

## Validation (all read-only)

```
$ python3 -m pytest tests/ada/test_lane_retention.py -q
34 passed in 0.41s
```

Dry-run BEFORE (HEAD code, fresh state):
```
== weekly lane-retention kk: 68 transcript(s) -> NLM (321 skipped), ... [dry-run]
```

Dry-run AFTER (this change):
```
== weekly lane-retention kk: 69 transcript(s) -> NLM (320 skipped), ... [dry-run]
```

Delta: `idc03/2026-10-12-f2290b16c4.md` flips skip→archive — its sid
exists only in `ada-ha-events-kk`. "no lane attribution" lines: 321→320.
This is the full available improvement on current data: kk has had no
sessions since ~2026-10-13/15, so there is no post-Oct-13 kk backlog to
reclaim — the remaining 320 skips are other lanes' transcripts,
correctly skipped by the kk run.

```
$ git status --porcelain
 M scripts/ada/lane-retention.py
 M tests/ada/test_lane_retention.py
?? docs/ssot/jobs/ada/2026-11-30-lane-retention-kk-attribution.yml
?? dispatch-outcome-20261130-184245-implement-fix-4-from-the-kk-me.md
```

## Notes / honest limits

- Live coverage check (read-only MDDB queries): kk union sids 68→79,
  transcript hits 68→69. michael also gains real coverage
  (events-michael current through 2026-11-30 → 30 hits vs 28). tony/dev
  events sids use a different session-id space (0 transcript hits) —
  harmless, they simply never match filenames.
- The fix is durable going forward: future kk sessions emit ops-events
  at runtime, so attribution survives another recall-summary stall.
  The DEGRADED warning makes any future total-lookup-failure visible
  in one journal line.
- Out of scope per task: reprocessing the 389 transcripts, deploying
  to idc03, live retention state, the CMS-only pilot decision, and the
  NotebookLM notebook 663ef269 repair (RCA fixes #2/#3 live in sibling
  dispatches).

## No-unauthorized-writes statement

All work stayed inside this worktree. Live checks were read-only
(ssh `find`/`cat`/`journalctl`, MDDB `/search` GET-equivalent POSTs,
NotebookLM-free dry-run path). The dry-run writes nothing: no state
file (`~/.cache/ada-lane-retention.json` absent before and after), no
NLM uploads (`--dry-run` skips `nlm_add_text`/`notebook_titles`), no
card comments, no ops events, no chaba events. No commits, pushes,
deploys, host changes, board writes, or ledger writes were performed.
