# Dispatch outcome — focus-inbox-render-handoff-flood cleanup

Card: `focus-inbox-render-handoff-flood` (OPS-2026/2036). Spec asked for
cleanup options on the 2026-12-07 focus-inbox flood residue and a review
of why `ada-ha-bank-devin-handoff` had ~251k live docs. Implemented the
spec's recommended (b)+(c) — keep committed history, cap future
accumulation — and found + fixed the actual bank-growth bug.

## Root causes found

1. **File flood** (stopped earlier same day): zombie
   `render-handoff-inbox.py` on macbook + dedup bugs; fixes already on
   master. Residue ~8,980 tracked yml files remained with no retention.
2. **Bank flood — the big one**: `dispatch_repos.bank_outcome_lessons`
   globbed `dispatch-outcome*.md` across the WHOLE worktree. Dispatch
   worktrees inherit every outcome doc ever merged to master (981
   files; 527 carry `lessons:` blocks; 1,589 lesson lines total), so
   every close-out re-banked the entire lesson history under a fresh
   `lesson/<tid>/<n>` key — ~1.5k docs per close-out, ~99%
   duplicates. No doc-count retention existed (maxRevisions caps
   revs/doc, not doc count). Result: 251,450 docs, ~12k/day growth,
   ~235k of them `lesson/` dupes.

## What changed (commit 2fb5546b0ea)

- `scripts/board/dispatch_repos.py` — new `_session_outcome_texts()`
  scopes the harvest to the session's OWN outcome docs: untracked
  `dispatch-outcome*.md` in a live worktree UNION names added by
  session commits (`git diff --name-only --diff-filter=ACMR
  origin/<default>...HEAD`, three-dot so merge-ins don't count);
  worktree-gone path diffs the session branch on repo_root and reads
  via `git show`. `bank_outcome_lessons` caps at 50 lines. This stops
  ~99% of new bank growth at the source.
- `scripts/board/focus-inbox-sweep.py` (new) — age sweep deletes
  top-level dated entries >30d (`FOCUS_INBOX_RETENTION_DAYS`), plus a
  dedupe pass collapsing identical-content reposts by filename slug.
  `handoff-*`/`TEMPLATE*`/non-dated names never touched.
- `scripts/board/kanban-commit.sh` — runs the age sweep every tick and
  dedupe once daily (gitdir date stamp); deletions ride the normal
  generated-paths commit. Best-effort, can't wedge the board commit.
- `scripts/ada/prune-old-docs.py` — scoped bulk rules: `key_prefixes`
  + `meta_any` per sweep; one `/v1/export` serves all rules per
  (collection, base); scoped rules have NO deleteWhere fallback (would
  delete out-of-scope docs) — they skip loudly on export 404.
- `docs/ssot/infrastructure/ssot.mddb-retention.yml` — two sweeps on
  `ada-ha-bank-devin-handoff` (leader, daily 09:30 idc03 job):
  `lesson/`+`answer/` >30d; `job/` >180d gated to terminal statuses
  (done/failed/superseded/answered) — running/awaiting-user docs are
  live state and never swept. `spec/`, `extract-*`, `devin-handoff/*`
  memory keys untouched.
- `docs/ssot/jobs/board/2026-12-07-focus-inbox-flood-cleanup.yml` —
  full job record.
- `scripts/devin/runner-tooling.manifest.json` — sha256 pin bump for
  dispatch_repos.py (pre-commit gate).

## Result / verify

- `python3 -m py_compile` clean; retention YAML parses; `entries()`
  emits both new rules; `tests.ada.test_lane_retention` 35/35 OK.
- `_session_outcome_texts` fixture-verified: historical master outcome
  docs ignored; session doc harvested untracked/committed/branch-only.
- `focus-inbox-sweep.py --dry-run`: 657 files >30d would go, 8,324 kept.
- First live effects: next kanban-commit tick deletes ~657 inbox files;
  daily prune job sweeps aged lesson/answer/job docs (bank is ~4 weeks
  old, so the ~235k backlog self-drains over Nov 23 -> early Jan as docs
  cross 30d; steady state ~1-15 lesson docs + a few job/answer docs per
  dispatch).

## Follow-ups (not done, noted in job record)

- Stuck-running `job/` docs: repair problem —
  `devin-dispatch-ledger-repair.py` runbook still pending deployment.
- Optional one-time count-cap drain of the lesson backlog — unnecessary
  given self-drain; can card if wanted.

lessons:
- dispatch worktrees inherit ALL committed dispatch-outcome-*.md from master — any glob over them harvests history, not the session; scope by untracked-files + three-dot diff vs origin/<default>.
- MDDB collections have maxRevisions (revs/doc) but NO doc-count cap — ledger-style keys (job/, lesson/) grow unboundedly without an explicit retention sweep.
- mddb deleteWhere/search can't express key-prefix scope; bulk export+client-side filter is the only safe path for prefix-scoped deletes — never fall back unscoped.
- runner-tooling.manifest.json pins sha256 of dispatch_repos.py — any edit needs the pin bumped in the same commit or pre-commit blocks.
- kanban-commit is the natural owner for focus-inbox retention: it already stages docs/ssot/focus-inbox/ every tick on the served checkout.
