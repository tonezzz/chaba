# Dispatch outcome — vault-yml-multi-writer-conflict-secrets-c36908

Card: `vault-yml-multi-writer-conflict-secrets-c36908` (ref SEC-3060)
Branch: `dispatch/20261223-113027-goal-resolve-multi-writer-git-`
Commit: `740a06ae429` — fix(git): ansible-vault files join GENERATED_RE upstream-wins (SEC-3060)

## What was found

- **Card premise correction:** the brief said "both idc03 (served writer)
  and tony-dell (exec checkout) run secrets-vault-sync". Verified false:
  `ssot.jobs.yml` declares the job only on `tony_dell`, the rendered unit
  exists only under `systemd/generated/tony_dell/`, and live
  `systemctl list-unit-files` on idc03/mn01/idc02/omen/macbook shows no
  secrets-vault-sync unit anywhere else. tony-dell is the sole scheduled
  vault.yml writer.
- **Real second-writer class:** ad-hoc vault edits pushed to master —
  e.g. `683067f6f75` (Devin Fleet, 2026-12-22 15:06) re-encrypted all
  6138 lines of `host_vars/idc03/vault.yml` alongside a
  `secrets-config.yml` change. ansible-vault AES256 re-encrypts the whole
  file per write, so ANY concurrent vault.yml change is a guaranteed
  whole-file conflict.
- **Incident mechanics (2026-12-22 ~15:00→19:24):** that upstream vault
  edit landed while tony-dell's exec checkout held unpushed
  vault-sync commits. Every `git pull --rebase` replay conflicted on
  `host_vars/idc03/vault.yml` — not in GENERATED_RE → rebase aborted →
  merge fallback hit the same conflict → exit 1, every 15 min, ~4.5h,
  until manual reset. Structural, not transient (matches the harvested
  KNOWN_PITFALLS lesson).

## What changed

- `scripts/git-safe-pull.sh` — `GENERATED_RE` default gains
  `^ansible/inventory/.*/vault[^/]*\.yml$` (covers `vault.yml`,
  `vault-become.yml`, `group_vars/all/vault.yml`, future `vault-*.yml`).
  Rebase + merge-fallback now resolve vault conflicts upstream-wins with
  the local side preserved as `.local-conflict-*`.
- `scripts/board/kanban-commit.sh` — same pattern added to its
  `SAFE_PULL_GENERATED_RE` override (the served checkout's pull path).
- `scripts/board/reconcile-local-conflicts.py` — non-card
  `.local-conflict-*` scan extended from `docs/ssot` to also cover
  `ansible/inventory` (new `NONCARD_SCAN_ROOTS` + `noncard_conflicts()`
  helper), so vault sidecars get flagged on the ops alert card and
  TTL-archived instead of accumulating invisibly.
- `scripts/secrets-vault-sync.py` — docstring corrected ("Runs on
  idc03" → tony_dell) + git-coordination paragraph.
- `docs/ssot/infrastructure/ssot.jobs.yml` — secrets-vault-sync note now
  records the single-writer policy and the GENERATED_RE mechanism.
- `tests/test-kanban-commit.sh` — new section P: three legs proving the
  incident scenario resolves cleanly (safe-pull rebase, kanban-commit
  pull with its override, SAFE_PULL_NO_REBASE merge fallback).

## Why upstream-wins is correct here

vault.yml is a producer-owned snapshot of live secrets — rotating vars
are re-read from `~/.config/secrets` env files every hourly run, so a
dropped local snapshot self-heals within one cycle. The losing side is
never deleted silently: it is preserved as an encrypted
`.local-conflict-*` sidecar and now surfaced/archived by the reconciler.

`dispatch_repos.py` (`_merge_in`, dispatch close-out/merge-sweep)
deliberately NOT changed: a session's vault.yml edit is paired content
with `secrets-config.yml` edits (see 683067f6f75) — auto-picking a side
would corrupt the pair, so those rare conflicts stay manual/visible.

## Verification

- `bash tests/test-kanban-commit.sh` — **109/109 pass** (was 106; +3
  vault legs: P1 rebase upstream-wins + sidecar, P2 kanban-commit pull,
  P3 merge fallback).
- `python3 scripts/board/reconcile-local-conflicts.py --selftest` — OK.
- Live check: temp repo with `ansible/inventory/host_vars/h/
  vault.yml.local-conflict-*` → reconciler expired+archived it to
  `~/.local/share/chaba-reconcile-archive/ansible/inventory/...`.
- Fleet state at dispatch time: tony-dell `chaba-repo-sync.service`
  Finished successfully every ~15min all day 2026-12-23; exec checkout
  `git status -sb` even with origin/master; secrets-vault-sync last runs
  (08:00–11:00) all `service_result=success`, pushes landing on attempt 2.
- No upstream drift on touched files (`git diff HEAD...origin/master`
  empty for all six) — clean merge expected.

## spec_coverage

```yaml
spec_coverage:
  - item: "Resolve multi-writer git commit collisions in secrets-vault-sync across hosts for vault.yml"
    status: done
    note: "vault*.yml under ansible/inventory added to GENERATED_RE upstream-wins in git-safe-pull.sh + kanban-commit.sh override; conflicts now auto-resolve with sidecar preservation instead of stalling pulls/pushes (tests P1-P3)."
  - item: "Ensure single-writer coordination for ansible-vault commits to prevent merge conflicts"
    status: done
    note: "Verified tony-dell is the ONLY scheduled vault.yml writer (no units on idc03/mn01/idc02/omen/macbook); policy codified in ssot.jobs.yml note + secrets-vault-sync.py docstring; coordination enforced at git layer for all writers."
  - item: "Verify that secrets-vault-sync jobs across hosts execute without git commit collisions on vault.yml"
    status: done
    note: "Current runs green (hourly pushes succeed); collision class proven resolved by new test legs simulating the exact 2026-12-22 incident on all three git paths. Live end-to-end confirmation accumulates via job-health-sweep/timer alerts on next real race."
```

## Notes for reviewers

- The card's "idc03 also runs secrets-vault-sync" premise was stale —
  worth correcting wherever it was observed (possibly an old hand-installed
  unit since removed, or confusion with `host_vars/idc03/vault.yml` being
  one of the FILES the tony-dell job writes).
- Residual manual-merge surface (deliberate): dispatch branches touching
  vault.yml + secrets-config.yml pairs still abort auto-merge on vault
  conflicts — correct behavior, rare, visible.
- `.local-conflict-*` vault sidecars are encrypted blobs (same at-rest
  protection as vault.yml); they now expire to the reconcile archive
  after NONCARD_TTL_S=24h (orphan: 7d).

lessons:
- "REBASE_HEAD lingers after a completed rebase — check .git/rebase-merge|rebase-apply dirs for in-progress state, not the pseudo-ref."
- "ansible-vault files are whole-file ciphertext: ANY concurrent write is a guaranteed conflict — they belong in GENERATED_RE upstream-wins because content is a regenerable snapshot of live secrets."
- "Card brief 'both hosts run X' claims need unit verification — secrets-vault-sync existed only on tony_dell; the real second writer was ad-hoc dispatch vault edits."
- "dispatch_repos._merge_in has its OWN GENERATED_RE (default ^docs/ssot/) separate from git-safe-pull — audit all three regexes when changing conflict policy; vault stayed manual there on purpose (secrets-config/vault pairing)."
