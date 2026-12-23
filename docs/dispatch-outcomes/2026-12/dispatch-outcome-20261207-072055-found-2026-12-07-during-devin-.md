# Dispatch outcome — exec-checkout-dell-diverged-854-stuck

## What was found

Two-layer wedge on `tony-dell:~/CascadeProjects/chaba` (exec checkout):

1. **Dirty index from a failed autostash pop** — `docs/ssot/jobs/kanban/2026-12-06-lesson-qc.yml` sat unmerged (stages 1/2/3) plus staged+unstaged job outputs (`experiments/gold-thb-usd-causality/*`, `stacks/web/public/apps/ha/ssot.ui.ha.yml`). The pop happened ~19:23 Dec 6; the checkout's own 854-commit-old `git-safe-pull.sh` predates the pop-conflict resolver, so the conflicted state persisted and blocked every pull.
2. **Amplifier: the sync timer itself was gone** — `chaba-repo-sync` was never declared for `host: tony_dell` in `ssot.jobs.yml` (hand-installed unit + `tony-dell-cadence.conf` 15-min drop-in). A rendered-units-prune sweep at 18:20 Dec 6 deleted the timer+service as undeclared ("Unit to trigger vanished" for 9 timers; the other 8 were foreign-pollution units correctly removed). So even when safe-pull could run, nothing invoked it — while hourly `secrets-vault-sync` kept committing `vault.yml` rotations locally (the 12 "diverged" commits) and `git-safe-push` could never converge.

## What was done (all verified live on tony-dell)

- Resolved unmerged `lesson-qc.yml` to HEAD (generated report; `stash@{0}` autostash retained).
- Committed the job outputs (`21eb857c915`).
- `git merge origin/master` — **zero conflicts**: `vault.yml` correctly resolved to the local side because merge-base vault.yml was byte-identical to upstream's (upstream hadn't touched it since divergence; the 12 local commits are strictly newer rotations).
- `scripts/git-safe-pull.sh` → exit 0; it rebased the 13 local commits onto freshest upstream.
- Restored `~/.config/systemd/user/chaba-repo-sync.{service,timer}` (rendered-spec content), enabled timer; verified `systemctl --user start chaba-repo-sync.service` → exit 0, "upstream already in HEAD", next fire +15 min via the existing cadence drop-in.
- Ran `scripts/secrets-vault-sync.py` → committed fresh idc03 rotating vars and `git-safe-push` **pushed master → origin on attempt 1** — entire backlog flushed through the designed path.
- Final state: `git rev-list --left-right --count HEAD...origin/master` = **0 0**, tree clean (3 untracked timestamped focus-inbox sync-failure reports left alone — single-writer rule).

## Deliverables in this worktree (dispatch branch, not pushed)

- `8b2b7b6c586` — declared `chaba-repo-sync` for `host: tony_dell` in `docs/ssot/infrastructure/ssot.jobs.yml` (durable fix; protects the restored unit from the next prune).
- `a1d887a445f` — incident report `docs/ssot/jobs/ops/2026-12-07-dell-exec-checkout-unwedge.yml`.

## How to verify

- `ssh tony-dell 'cd ~/CascadeProjects/chaba && git rev-list --left-right --count HEAD...origin/master'` → `0 0`
- `ssh tony-dell 'systemctl --user list-timers chaba-repo-sync.timer'` → NEXT scheduled ~15 min cadence
- `journalctl --user -u chaba-repo-sync.service -n 5` on tony-dell → exit 0 runs resume

## Follow-ups (not done, noted on card + report)

- Exec checkouts have no declared push/janitor path — local commits (vault-sync, job outputs) only flush when a push-path job happens to run. Worth a card if not already covered.
- The 8 other vanished timers were foreign units — correct cleanup, no action.

lessons:
- A "skipped pull / already in HEAD" no-op can mask a wedged checkout: verify `rev-list --left-right --count` against origin, not just the journal skip line.
- rendered-units-prune deletes any rendered unit not declared for the host in ssot.jobs.yml — hand-installed timers on exec hosts MUST be codified or they vanish on the next sweep.
- An exec checkout runs its own (possibly ancient) copy of git-safe-pull.sh — conflict-resolution fixes upstream don't protect a stale checkout; manual recovery may be required.
- merge-base equality check (`git show <base>:file | sha256sum` vs `origin/master:file`) is a fast way to prove which side of an encrypted/generated file is strictly newer before resolving.
- vault-sync commits are safe to keep: the job re-reads live `~/.config/secrets` files, so merging with the newest local vault.yml loses nothing — the next run rewrites current values anyway.
