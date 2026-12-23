# dispatch-outcome — repo-sync-recover-probe-misses-served-ch-3e3eb4

Card: `repo-sync-recover-probe-misses-served-ch-3e3eb4` (OPS-2051, high)
Worktree: `dispatch/20261207-153153-repo-sync-recover-probe-misses` — NOT pushed.

## What changed

`ansible/playbooks/repo-sync-recover.yml` — the probe now covers every
declared long-lived chaba checkout per host, not just the canonical exec
`~/CascadeProjects/chaba`. Discovery = every `~/CascadeProjects/chaba*`
entry that has (a) `.git` as a directory (excludes linked worktrees),
(b) a `<gitdir>/chaba-role` stamp, and (c) repo markers
(`scripts/git-safe-pull.sh` + `docs/ssot/`). Sibling `chaba-*` projects
that are different repos (raceman/kbman/h3) fail (b)+(c) and are excluded.

- Probe emits one JSON object per checkout (`checkouts:`) with role,
  class, path, behind/ahead/dirty/in-progress/index-lock/sync_result;
  per-checkout attention classes incl. a new `probe-error` (one bad
  checkout no longer sinks the host's whole report).
- Attention labels are per-checkout: `chaba-tony-dell=diverged` instead
  of host-only. Summary fingerprint now `host:label1+label2` gated on
  `attention_host` so empty labels can't leak into the fingerprint.
- `tooling_refresh` extended to every checkout classed
  current/clean-behind/wip-behind — including the served writer (its
  kanban-commit pulls through git-safe-pull.sh every ~15min, so a stale
  copy there is the highest-value refresh target).
- Recovery is UNCHANGED and exec-checkout-only: non-exec checkouts are
  classified/reported/alerted, never auto-pulled — the served writer
  self-heals via kanban-commit; job/readonly have their own sync lanes.

`docs/ssot/infrastructure/ssot.jobs.yml` — `note:` fields updated for all
four `ansible-repo-sync-*` jobs to document the widened probe coverage
and exec-only recovery boundary. Notes do not render into generated
units (only `name:` does) — no unit drift.

Trail doc: `docs/ssot/jobs/infrastructure/2026-12-07-repo-sync-recover-multi-checkout.yml`

## Why this fixes the incident

2026-12-07: idc03's served writer `chaba-tony-dell` diverged 93-ahead/8-
behind for hours; `git-safe-pull` refused ("pull needs manual
resolution"); kanban-commit failed every ~15min tick while the probe
only watched the exec checkout which probed clean. With this change the
served checkout is probed every run: `diverged` is an attention class →
board_notify fires a card on the daily 06:45 report (and the weekly/daily
recover runs) the first time it happens, instead of hours later via a
side channel. Any ahead+behind divergence is caught regardless of size —
the served-checkout-watchdog thresholds (behind>50/ahead>200) still miss
small divergences; that lane is complementary and unchanged.

## How to verify

- `cd ansible && ansible-playbook playbooks/repo-sync-recover.yml
  --syntax-check` → RC=0 (also `--list-tasks` clean).
- First real exercise: next `ansible-repo-sync-report` run (daily 06:45,
  idc02) — per-host reports at
  `reports/ansible-benchmark/repo-sync-recover/<host>.yml` now include a
  `checkouts:` array; idc03's report should list `chaba` (exec) +
  `chaba-tony-dell` (served) + job checkouts.
- Manual spot check: `ansible-playbook playbooks/repo-sync-recover.yml
  --limit idc03` from a host with fleet ssh — report-only, safe.

## Test evidence (dispatch-local)

- Embedded probe python extracted and run against fabricated repos in
  /tmp/cptest: all classes classified correctly (clean-behind,
  wip-behind, diverged 93/8, ahead-only, on-branch, bad-origin, missing);
  linked worktree, unstamped dir, and different-repo stamped dir all
  correctly excluded.
- tooling_refresh python verified end-to-end on the same fixtures:
  refreshed files on healthy clones, preserved locally-modified and
  locally-present-untracked files, skipped diverged/on-branch checkouts.
- Live probe run against con01's real exec checkout: wip-behind
  behind=134, fetch+status path exercised for real.
- Full fleet ansible run NOT performed from the dispatch worktree
  (no deploy/push authority; the daily timer is the intended exerciser).

## Commits

- `ansible/playbooks/repo-sync-recover.yml` — multi-checkout probe +
  per-checkout attention + tooling_refresh coverage.
- `docs/ssot/infrastructure/ssot.jobs.yml` — job notes updated.
- `docs/ssot/jobs/infrastructure/2026-12-07-repo-sync-recover-multi-checkout.yml`
  — job doc.
- This outcome file.

lessons:
- ansible shell-task arg splitting treats an apostrophe inside a python heredoc comment as an unbalanced quote — keep apostrophes out of comments inside `shell: |` blocks.
- Linked git worktrees carry a .git FILE, not a directory — `test -d .git` discriminates real clones from worktrees when enumerating checkouts.
- hostvars facts set under `when:` are absent (not false) on skipped hosts — guard summary expressions with `selectattr('x','defined')` before truthiness or empty strings leak into join() fingerprints.
