# Dispatch outcome — superseded-branch-audit-deadline-partial-output (OPS-2653)

## What I found

The card's core fix (option B — global run deadline + partial
latest.{json,md}) was **already merged to master** before this dispatch
ran: commit `e048cddf418` (2026-12-19 12:56, via the tony-omen timeout
dispatch) added `--max-runtime`/`BRANCH_AUDIT_MAX_RUNTIME` (default
1200s), `class=skipped/method=deadline` entries for unreached refs in
all three audit loops (local / detached worktree / remote head), a
deadline check inside `patch_equiv_evidence`'s per-commit scan, and the
`skipped` row in the markdown digest. Its commit message explicitly
states it subsumes OPS-2653, and the job doc
`docs/ssot/jobs/ops/2026-12-19-superseded-branch-audit-tony-omen-timeout.yml`
documents a prior live verification.

## What I changed (commit 3b569f99ca2 on the dispatch branch)

- `scripts/ops/superseded-branch-audit.py`
  - `load_repos` now dedupes rows by `realpath` — optional fix C's cheap
    half. The bundled `scripts/devin/dispatch-repos.conf` lists `ada-pi`
    as a legacy alias of `~/CascadeProjects/ada-voice`, so hosts without
    `~/.local/share/devin-dispatch/repos.conf` (idc02) audited
    ada-voice twice. First occurrence wins → canonical name kept.
  - `ctx['deadline']` (per-repo upstream patch-id map budget) is now
    `min(repo_start + 600s, run_deadline)` — closes a residual window
    where a late-starting repo could build its pid map ~550s past the
    global deadline.
- `tests/ops/test_superseded_branch_audit.py`: +1 test
  (`test_load_repos_dedupes_alias_paths`). 10/10 pass.
- `docs/ssot/jobs/ops/2026-12-19-superseded-branch-audit-deadline-verify-dedupe.yml`:
  trail doc with verification evidence and residual notes.

## Options deliberately not taken

- **A (timeout 30m→60m):** not applied — the script self-limits at
  1200s, comfortably under `TimeoutStartSec=1800`; raising the unit
  timeout without raising the script budget is a no-op. Matches the
  prior dispatch's documented decision.
- **C remote-head bounding:** not applied — the run deadline already
  bounds total work; skipping old `origin/dispatch/*` refs would reduce
  report completeness for marginal gain. Ref growth stays visible via
  the `skipped` class count.

## Verification (done-when OR-branch satisfied)

`python3 scripts/ops/superseded-branch-audit.py --repo chaba --no-fetch
--max-runtime 20` against the real tony-dell chaba exec checkout
(~1032 refs): finished in **20.3s**, classified 19 local refs,
marked **168 local + 842 remote refs `skipped:deadline`**, wrote
`latest.json`/`latest.md`, exit 0. Output landed in the gitignored
`reports/branch-audit-verify/` inside this worktree.

idc02 picks the fix up via `chaba-repo-sync.timer` (hourly) and
self-verifies on the next Sunday 06:30 +07 run; expect a large
`skipped` count there by design (~2.5k refs vs the 20m budget).

## How to verify

- `python3 -m pytest tests/ops/test_superseded_branch_audit.py -x -q` → 10 passed
- Re-run the truncation command above; inspect
  `reports/branch-audit-verify/latest.json` for `method: "deadline"` entries.

lessons:
- Check `git log` on the target file before implementing — the deadline fix (e048cddf) had already landed via a sibling dispatch ~2h before this card was queued; the remaining work was verification + the optional slice.
- `load_repos`-style whitelist parsers should dedupe by realpath: legacy alias rows (ada-pi -> ada-voice) silently double per-ref audit cost on hosts missing repos.conf.
- Per-sub-budget deadlines (pid-map 600s) must be capped by the global run deadline or a late-starting repo can overrun the global bound by minutes.
