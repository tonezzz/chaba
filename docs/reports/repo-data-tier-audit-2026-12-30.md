# Repo data-tier audit — edge-exhaust + git history (2026-12-30)

Follow-up to OPS-3165 repo-bloat pass; card `repo-data-tier-decision-edge-exhaust-83m-f9b9b2`.
Tony's 2026-12-25 answer on the prior request was "schedule edge-exhaust
data-tier audit as a separate card" — no such card was ever filed, so the
audit ran inline in this dispatch. All numbers below verified in this
worktree on 2026-12-30.

## Facts

| Metric | Value |
|---|---|
| `.git` pack size (`git count-objects -vH`) | **866 MB** (was 844 MB on 12-25 → +22 MB / 5 d ≈ 4–5 MB/day fleet-wide) |
| `docs/reports/edge-exhaust/` worktree | **84 MB / 137 files** |
| edge-exhaust blobs in ALL git history | **87 MB** (~10% of pack) — only 363 objects ever, all added in a 12-day burst 2026-12-15 → 12-26, quiet since |
| GitHub soft repo limit | ~5 GB — we are at ~17% |
| Clone cost model | dispatch worktrees share the object store (`git worktree add`) — the 866 MB is paid only by **fresh clones** (new hosts, CI, laptop re-clones), not per-dispatch |

## edge-exhaust inventory

- 60 JSON, 48 MD, 19 CSV, 7 CSV.GZ, 2 log, 1 py.
- One subdirectory dominates: `vi-us-universe-bound-2026-12-15/` = **73 MB**
  (4 per-tier backtest JSONs of 2.3–32 MB + scores/replay files). The other
  136 files total ~11 MB.
- Script surface: **61 .py files** mention `edge-exhaust`; **38 files
  (6.6 MB)** are referenced by literal filename; the rest are reached via
  directory globs.
- Live consumers (verified by reading the scripts, not just grep hits):
  - `scripts/board/trading-verdicts-index.py` — reads every `*.md` report
    into the verdicts index.
  - `experiments/trading-strategy-eval/surrogate_screen.py` — globs
    `edge-exhaust/*.json` + grid CSVs.
  - `experiments/trading-strategy-eval/meta_policy_daily_marks.py` —
    globs the dir for the newest `vi-*.json`.
  - `scripts/vi-us-universe-bound.py` — **reads the 73 MB run dir**
    (`vi-backtest-us-t{1..4}-*.json`, `vi-us-replay-*.json`,
    `vi-us-scores-t4-*.json`) to assemble the bound report. Its report
    (`vi-us-universe-bound-2026-12-15-report.json` + `.md`) is already
    generated; re-running requires the raw JSONs or an expensive
    vi-backtest re-run per tier.
  - `scripts/vi-us-universe-tiers.py`, `scripts/vi-paper.py`,
    `scripts/vi-th-*.py`, `scripts/vi-cohort-decay.py`, etc. — PIT
    evidence reads of the smaller referenced JSONs.
- Dozens of kanban cards (live + archive) and ~16 `docs/ssot/jobs/`
  records cite edge-exhaust paths — mostly historical provenance, but the
  path is the canonical citation format.
- Tests: no test reads the data files; `tests/test_trl_scoreboard.py`
  uses `edge-exhaust-*` as card-id strings, `test_vi_us_score_pit.py` /
  `test_vi_paper_rankvbt_shadow.py` mention paths in docstrings only.

## Other flagged items

- `.dispatch-scratch/` — already gitignored (commit 92d32ac, 12-24);
  one 8 KB gitlink (`chaba-phone-repo`, mode 160000) remains tracked.
  Trivial.
- `*.pyc` — already gitignored.
- `ncm-code-blocks/ncm-trained/` — ~27 MB of `.pt` data
  (`data-v2/sudoku_train.pt` 17 MB, `data/sudoku_train.pt` 4.3 MB,
  `data-pack/*.pt` ~6 MB). Last touched 12-13/12-24; one lab card open
  (`ncm-code-blocks-detail-composer`). `.gitignore` already excludes
  `ncm-code-blocks/official-ncm/*.pt` but not `ncm-trained/*.pt`.

## History-rewrite math

Purging edge-exhaust from all history saves **≤87 MB of the 866 MB pack
(~10%)** — and JSON blobs delta-compress, so the real saving is likely
less. Costs: `git filter-repo`/BFG rewrite, force-push to master
(ruleset bypass or coordinated window), every clone re-clones, in-flight
dispatch branches rebase or die. Verdict: **not worth it** at current
size; revisit only if `.git` approaches ~2 GB or clone time becomes a
reported problem.

## Options put to Tony

1. **Status quo (recommended)** — keep everything in git. The data is
   live working data with real script consumers; the program is quiet
   but resumable; 866 MB is far under limits and only fresh clones pay.
   Revisit triggers: `.git` > ~2 GB, edge-exhaust program resumes and
   adds >100 MB, or clone time becomes a reported problem.
2. **Surgical cold-bulk move** — `git rm` the 73 MB
   `vi-us-universe-bound-2026-12-15/` data JSONs after copying them to the
   host data tier (`~/CascadeProjects/chaba-data`), keep the `.md`
   reports + `report.json` + all script-referenced files in git, and
   repoint `vi-us-universe-bound.py` `DEFAULT_DIR` at the tier path.
   Saves 73 MB of worktree + all future growth; history keeps the 73 MB
   unless a rewrite is also done. Medium effort, one script patch.
3. **Full edge-exhaust data-tier move** — all 84 MB out to external
   storage + gitignore + manifests; every consumer path audited and
   repointed. Highest effort; card/job citations become stale pointers.
4. **History rewrite anyway** — BFG/filter-repo purge of edge-exhaust +
   `.dispatch-scratch` media + `*.pyc` + mddb `.db` from all history.
   Saves ≤~90 MB; requires force-push + fleet re-clone. Not recommended.

For `sudoku_train.pt` (~27 MB): same call — leave it; if NCM goes dormant,
gitignore future `ncm-trained/**/*.pt` rather than rewriting history.

## Recommendation

Option 1 (status quo) now, with the revisit triggers above written into
this report so the next bloat pass has a decision rule instead of
re-litigating. Option 2 is the fallback if clone size or disk pressure
becomes real — it is scoped tightly enough to execute in one dispatch.
