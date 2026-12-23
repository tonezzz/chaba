# Dispatch outcome — llm-key-hygiene-dead-keys-cleanup (verify_only)

Card: `llm-key-hygiene-dead-keys-cleanup-df40a4` (SEC-1696), action class `verify_only`,
runner con01, 2026-12-03 ~16:49 +0700.

## What this run was

The substantive SEC-1696 work landed before this dispatch spawned: PR #290
(d83ce48, slot codification + verify-llm-keys.yml), PR #291 (bc807ac, dead-slot
removals + rotation adoption), 6e783f44 (or-next-key rotation + tombstones), and
d2bb54d3 (tony-or-devnest-fable.env tombstone) — all on origin/master. The card
was auto-routed `task_class=verify_only` at 16:46, so this session verified the
claimed end-state, fixed one SSOT drift, and carded the residuals.

## Verified (repo-side, from this worktree)

- Dead slots removed from `secrets_slots`: tony-dell `devnest-branch-code-fable-202611.txt`,
  `gemini-mic-test.env`, `or-tony-mddb.txt`; tony-omen `devnest-branch-code-fable-202611.txt`,
  `yomi-process.env` — all absent from `ansible/inventory/host_vars/*/vars.yml`.
- `tony-or-devnest-fable.env` tombstoned (slot still declared, vault emptied —
  same pattern as the or-next-key tombstones; key expires 2026-12-04, zero
  consumers, lifecycle tracked by new card SEC-1705 `llm-key-rotation-automation`).
- idc03 `or-tony-mddb.txt` correctly NOT removed — it was rotated to a valid key
  on 2026-11-30 (`docs/ssot/jobs/infrastructure/2026-11-30-idc03-or-key-rotation.yml`).
- `gemini-mic-test` app (`stacks/web/gemini-mic-test/`) reads `GEMINI_API_KEY` from
  process env; its secrets file was a dead-key store with consumers=[] — removal consistent.

## Changed

- `docs/ssot/infrastructure/ssot.secrets.yml` — gemini-ops credential entry still
  listed `~/.config/secrets/gemini-mic-test.env` on tony-dell as a live slot after
  PR #291 deleted it. Marked `status: removed 2026-12-03 (SEC-1696, PR #291)`.
  Commit `8a076d8` on `dispatch/20261203-164915-llm-key-hygiene-dead-keys-clea`
  (not pushed — dispatcher merges at close-out).

## Carded

- **SEC-1706** `llm-key-residuals-omen-dell-leaked-gemin-10d1c8` (backlog, high):
  1. omen/dell copies of leaked gemini key …dRUCiA still pending rotation
     (PR #291 deferred; key leaked 2026-09-21 — live copies on two hosts).
  2. tony-macbook `devnest-branch-code-fable-202611.txt` — same file removed from
     dell/omen as a dead OR key; macbook copy never probed.
  Both need a vault-capable controller (tony-dell/idc03); con01 has no
  `~/.config/secrets/ansible-vault-password` and no ansible binaries.

## Not verifiable from con01

Live-file deletions on tony-dell/tony-omen, vault plaintext contents, and a
verify-llm-keys.yml fleet re-run (needs ansible + vault password + fleet SSH).
The 16:45 comms report `secrets-converge --check` clean on all three touched
hosts post-apply; consumer-side proof (embed-bench OR lane, fleet probes) was
verified by the executing session, not re-verifiable here.

## How to verify

- `git log --oneline origin/master` — bc807ac, d2bb54d3 present; dispatch branch
  adds 8a076d8 (SSOT slot status).
- `grep -n "gemini-mic-test" ansible/inventory/host_vars/tony-dell/vars.yml` → absent;
  `docs/ssot/infrastructure/ssot.secrets.yml:232` → status removed.
- Board: card comms carry the full verify_only summary; SEC-1706 holds residuals.

lessons:
- verify_only dispatches on con01 cannot decrypt ansible vaults (no
  ~/.config/secrets/ansible-vault-password, no ansible binaries) — vault-content
  verification and fleet playbook re-runs must be delegated to a controller host.
- PR-scoped secret cleanups can leave same-named slots on hosts outside the PR's
  --limit (tony-macbook devnest-branch-code-fable survived dell/omen removal) —
  grep ALL host_vars, not just the hosts named in the commit message.
- ssot.secrets.yml slot lists drift after secrets cleanup PRs — the gemini-ops
  entry still claimed a deleted file; check SSOT credential `slots:` blocks when
  verifying a secrets-removal card.
- Card comms text is truncated mid-sentence (~400 chars) — the durable record is
  the merge commit message, not the comms entry.
