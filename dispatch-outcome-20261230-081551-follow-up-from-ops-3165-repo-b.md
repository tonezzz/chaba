# Dispatch outcome — repo-data-tier-decision-edge-exhaust-83m-f9b9b2

Attempt 2 (attempt 1 failed at lane gate — fleet devin concurrency cap,
never started). Ran on idc02, 2026-12-30.

## What was done

This is a decision card. Tony's 2026-12-25 answer to the prior request
("Schedule edge-exhaust data-tier audit as a separate card") never
produced a card or action, so the audit ran inline here.

Verified facts (all in-worktree, 2026-12-30):

- `.git` pack = **866 MB** (`git count-objects -vH`), up ~22 MB since the
  12-25 figure of 844 MB. GitHub soft limit ~5 GB → ~17%.
- `docs/reports/edge-exhaust/` = **84 MB / 137 files**; 73 MB of it is the
  single `vi-us-universe-bound-2026-12-15/` run dir. Only 363 objects ever
  committed under that path → **87 MB total history footprint (~10% of
  pack)**, all from a 12-day burst 12-15→12-26; quiet since.
- Consumer audit: 61 .py files mention edge-exhaust; 38 files (6.6 MB)
  referenced by literal name; live glob/dir consumers confirmed in
  `trading-verdicts-index.py` (all *.md), `surrogate_screen.py` (*.json +
  CSVs), `meta_policy_daily_marks.py` (newest vi-*.json), and
  `vi-us-universe-bound.py` which **reads the 73 MB run dir** to build its
  report. No test reads the data files.
- `.dispatch-scratch` already gitignored (92d32ac, 12-24); `*.pyc`
  gitignored; one 8 KB gitlink remains — trivial.
- `ncm-code-blocks/ncm-trained/` ≈ 27 MB of `.pt` (sudoku_train.pt 17 MB +
  others); dormant since 12-13/12-24, one lab card open.
- Clone-cost nuance: dispatch worktrees share the object store, so the
  866 MB is paid only by fresh clones, not per-dispatch.

## Deliverable

- `docs/reports/repo-data-tier-audit-2026-12-30.md` — full audit +
  options + recommendation (committed on the dispatch branch,
  08f83f68602).
- Board request `audit-done-docs-reports-repo-data-tier-a-81e6dc` raised
  with 4 options; suggested = **status quo** (keep in git; revisit if
  `.git` > ~2 GB or the edge-exhaust program resumes and adds >100 MB).
  Fallback option scoped: surgical `git rm` of the 73 MB
  vi-us-universe-bound data JSONs to the host data tier + repoint one
  script. History rewrite assessed and not recommended (saves ≤~90 MB at
  force-push + fleet re-clone cost).

## spec_coverage

- item: "EDGE-EXHAUST DATA TIER decision for Tony (options a/b/c +
  vi-* script path audit first)"
  status: done
  note: audit executed inline (inputs-vs-outputs + consumer map in the
  report); decision request raised with refined options — awaiting Tony.
- item: "HISTORY REWRITE decision (check du -sh .git first; only if
  hurting)"
  status: done
  note: .git=866MB measured; rewrite math shows ≤87MB (~10%) recoverable —
  included as option 4 with not-recommended verdict.
- item: "ncm-code-blocks sudoku_train.pt 17MB same data-tier question"
  status: done
  note: ~27MB total .pt under ncm-trained; covered in report + request
  context (leave; gitignore future .pt if NCM dormant).

## How to verify

- Report: `docs/reports/repo-data-tier-audit-2026-12-30.md`
- Request on card: `audit-done-docs-reports-repo-data-tier-a-81e6dc`
- Reproduce key numbers: `git count-objects -vH`,
  `du -sh docs/reports/edge-exhaust`,
  `git rev-list --objects --all -- docs/reports/edge-exhaust | wc -l`
  (=363).

lessons:
- Decision cards answered with "schedule X as a separate card" can leave
  no active action — check board-api for whether the follow-up card was
  actually filed before assuming it exists; running the audit inline in
  the decision dispatch is the faster close.
- `git rev-list --objects --all -- <path> | git cat-file --batch-check`
  gives exact per-path history blob bytes — cheap way to price a
  history-rewrite decision.
- Dispatch worktrees share the object store, so "clone size" costs only
  hit fresh clones — factor that into data-tier arguments before
  recommending moves.
