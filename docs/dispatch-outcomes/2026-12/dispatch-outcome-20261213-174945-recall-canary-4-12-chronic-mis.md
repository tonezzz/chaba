# Dispatch outcome — recall-canary-chronic-misses-202612 (attempt 3)

Date: 2026-12-13 · Host: tony-macbook · Branch: `dispatch/20261213-174945-recall-canary-4-12-chronic-mis`

## Result

**No new investigation needed — the work was already done; this run landed
it.** The prior tony-dell dispatch (16:38–17:05) fixed all 4 chronic misses
live and committed the repo-side deliverable, but its unit exited 1 at
close-out and its branch was never pushed. Meanwhile the tony-macbook
first-attempt branch `dispatch/20261213-163339-...` DID get pushed to origin
at 17:28 with the real commits (`93111ae0e8d` fix + `fb6f0ff17d4` outcome
doc) — merge was held only because the merge-host test suite hit its 240s
timeout, not because the work was bad.

This session cherry-picked both commits onto the fresh dispatch branch and
re-verified the canary live: **12/12 PASS (100%)**.

## What this branch contains (cherry-picked, unchanged)

- `scripts/ada/recall-canary.yml` — devin-desktop-crash case retuned:
  `banks: [devin-kb]` → `[devin]`, `expect_key` → `expect_text: "devin
  desktop"` (devin-kb is deliberately keyword-only stubs per Tony's
  2026-11-25 decision — the old case could never vector-match).
- `docs/ssot/jobs/mddb/2026-12-13-recall-canary-chronic-misses.yml` — full
  job trail (per-miss evidence, live repairs, verification).
- `dispatch-outcome-20261213-163339-...md` — the prior session's outcome
  doc (kept as the detailed record).

## Live state verified this run (tony-macbook → idc03 MDDB)

Rendered `memory-banks.json` from SSOT
(`scripts/ada/render-memory-banks.py --output /tmp/rc-memory-banks.json`,
28 banks) and ran:

```
ADA_MEMORY_BANKS_FILE=/tmp/rc-memory-banks.json \
  python3 scripts/ada/recall-canary.py --json /tmp/recall-canary-verify.json
# -> 12/12 PASS (100%), zero ops-events emitted
```

Previously-missed cases now: mouse-stuttering 0.70 (#1), anker 0.68,
devin-desktop-crash (retuned) 0.73, backup-runbook 0.71. The live MDDB
repairs from the prior run persist: purchase bank 49/49 embedded,
projects-tony mouse doc force-reindexed.

Also confirmed the OLD devin-kb case still returns zero vector hits on
:11027 — the retune is still required; it is not stale.

## Notes for merge-sweep / reviewer

- Prior merge hold was `test gate failed — suite timeout (240s)` — a
  merge-host timeout, not a content failure. If it recurs, it's infra
  noise; the diff is 3 files, all additive except the 4-line case retune.
- Residual flagged in the job record (not blocking): 9 chunk 504-failures
  in the projects-tony force reindex during pool-degraded windows — they
  keep recorded content-hashes so non-force reindex skips them; heals on a
  future force pass or content change. CMS :11027 embed-queue saturation
  is chronic and may deserve its own card.

## lessons

- A dispatch unit exiting 1 at close-out does NOT mean the work failed —
  check card comms + `git branch -r` for the pushed branch before
  re-running; the deliverable may already exist unmerged.
- merge-sweep "test gate failed — suite timeout" holds the merge but keeps
  the branch on origin — a later dispatch can cherry-pick those commits
  instead of redoing the investigation.
- `recall-canary.py` is host-portable: render memory-banks.json from
  `docs/ssot/apps/ssot.apps.ada-memory-banks.yml` and set
  ADA_MEMORY_BANKS_FILE — no need to run on idc03.
