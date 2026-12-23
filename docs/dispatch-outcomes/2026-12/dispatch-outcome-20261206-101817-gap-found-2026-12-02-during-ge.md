# Dispatch outcome — secrets-subdir-env-vault-gap (attempt 3: conflict resolve)

Date: 2026-12-06 · Worktree: dispatch-wt-20261206-101817-gap-found-2026-12-02-during-ge · Host: mn01

## What this run was

Not a re-implementation — a merge-conflict resolution. merge-sweep could not
land `dispatch/20261205-070915-gap-found-2026-12-02-during-ge` (attempt 1,
idc02): its single wip checkpoint commit `d53f5e696c9` conflicted with
origin/master in `secrets-config.yml`, `vault.yml`, `roles/secrets/tasks/main.yml`.
Tony answered the merge-conflict request: "resolve — let devin resolve the
conflict and land it".

## What I found

- Attempt 1 did all the live work (role subdir-slot support, 4 idc03 slot
  declarations, vault entries, converge + rotation round-trip proof) but its
  checkpoint commit stayed local to idc02 — never pushed.
- Attempt 2 (`dispatch/20261205-082122`, commit `a80dcd47e00`) ported the
  same work onto current master and auto-merged as `fda94a4c`. It is fully
  landed.
- Fetched the stranded head from idc02's repo clone
  (`git fetch idc02:~/CascadeProjects/chaba refs/heads/dispatch/20261205-070915-...`
  → `d53f5e696c9`; the idc02 worktree was already GC'd).
- Supersession check before resolving: decrypted master `vault.yml` (via
  idc02's vault password, grep for slot keys only) contains all four
  `secrets_vault` subdir entries; tree-diff of every shared file showed the
  old commit contributes zero `+` lines outside vault ciphertext noise —
  master is a strict superset (attempt-2 port + newer upstream work:
  hotmail-graph slot, openrouter tombstones, SEC-1801 rotating_vars,
  SEC-1829 jev-url fix).

## What changed (this branch)

- Merge commit `009d3515aac` merging `d53f5e696c9` into the dispatch branch:
  all 3 conflicts resolved to master content; kept the attempt-1
  `dispatch-outcome-20261205-070915-*.md` (historical record); dropped the
  three `scratch-*.py` one-off migration probes (recoverable from `d53f5e6`).
  Net delta vs master: +1 outcome doc. Once this branch lands, `d53f5e6`
  is an ancestor of master — the stranded branch is landed by construction.
- `docs/ssot/jobs/security/2026-12-06-secrets-subdir-env-conflict-resolution.yml`
  — resolution runbook/trail.
- This outcome doc.

## Verification

- `git diff --cached origin/master` at merge resolution: only the outcome
  doc added — zero content risk.
- Re-ran `scripts/ansible-run.sh playbooks/secrets-converge.yml --check
  --limit idc03` from an idc02 temp worktree pinned at origin/master
  `66ea1f4b9df` (current, post ~20 vault-sync commits): `ok=6 changed=0
  failed=0`; all 4 subdir slots audit `mode=0600 | vault_backed=True |
  config_backed=True` (tony-ha 9 consumers; ada-ha/kk-ha/michael-ha lanes);
  no DRIFT/MISSING. Temp worktree removed.
- Card "done when" state: tony-ha/backend.env vault-backed ✓ (vault +
  converge --check), converge --check audits it ✓ (re-verified on current
  master), rotation round-trip vault→host→restart ✓ (proven 2026-12-05,
  job doc `2026-12-05-secrets-subdir-env-vault.yml`; role restart logic
  unchanged since).

## How to verify

- `git log --oneline origin/master..HEAD` on this branch shows the merge;
  after merge-sweep lands it, `git merge-base --is-ancestor d53f5e696c9
  origin/master` returns true.
- `ssh idc02` then in a master checkout: `scripts/ansible-run.sh
  playbooks/secrets-converge.yml --check --limit idc03` → 4 backend.env
  slots `vault_backed=True`.

lessons:
- A stranded dispatch branch whose work was re-landed by a later attempt
  resolves by merging the old head and taking master content for every
  conflict — the old head becomes an ancestor, so it reads as landed with
  zero content risk.
- `git diff <master> <old-head>` filtered to `^+` lines is a fast
  supersession check; vault.yml shows only ciphertext noise — decrypt and
  grep slot keys (on a controller host) to confirm vault parity.
- ansible-run.sh needs a controller with
  ~/.config/secrets/ansible-vault-password; mn01 lacks it — run inventory
  playbooks from idc02/tony-dell, optionally in a `git worktree add
  --detach /tmp/... origin/master` so the check tests exact master without
  touching the exec checkout.
