# Dispatch outcome — secrets-subdir-env-vault-gap (SEC-1647), attempt 2

Date: 2026-12-05 · Worktree: dispatch-wt-20261205-082122-gap-found-2026-12-02-during-ge · Host scope: idc03 (+ read-only fleet sweep)

## What this run did

Attempt 1 (worktree `dispatch-wt-20261205-070915-…`, idc02) did ALL the live
work — declared the 4 subdir slots, vault-backed them, applied converge,
restarted consumers, proved a vault→host→restart rotation round-trip — but
ended with 11 uncommitted files and a failed checkpoint commit, so merge-sweep
counted it a failed dispatch. This run recovered that work and landed it:

- Ported the identical file set onto the newer base (fdd6889943f): role
  `secrets/tasks/main.yml` (relative-path slot names + 0700 parent dirs),
  `verify-llm-keys.yml` (recursive undeclared scan skipping quarantine dirs),
  idc03 `secrets-config.yml` (non-secret flag split), idc03 `vars.yml` (4 new
  `secrets_slots`: `tony-ha/backend.env` 9 consumers, `ada-ha/backend.env`,
  `kk-ha/backend.env`, `michael-ha/backend.env`), `ssot.secrets.yml` coverage
  notes, and `docs/ssot/jobs/security/2026-12-05-secrets-subdir-env-vault.yml`.
- Rebuilt `idc03/vault.yml` by merging the 4 `secrets_vault` entries (text-level,
  preserving `!vault`/`!unsafe` tags) onto the CURRENT HEAD vault — upstream had
  since converted `openrouter.env` to a raw `content:` slot
  (or-vault-dead-key-slots-idc02-idc03); that change was kept, the stale
  `OPENROUTER_API_KEY` var correctly dropped. Re-encrypted; decrypt round-trip
  verified byte-identical.
- Scratch helper scripts from attempt 1 (scratch-*.py) intentionally NOT
  committed — one-off tooling, live evidence already in the job SSOT.

## Result / verification (this run)

- `secrets-converge --check --limit idc03`: all 4 slots audit
  `mode=0600 | vault_backed=True | config_backed=True` with correct consumer
  lists; slot-name validation passes for all 54 slots.
- `secrets-converge --check -e secrets_apply=true --diff --limit idc03`:
  every env-slot `copy` reports **ok (zero content drift)** — the merged
  vault+config renders byte-identical to the live files attempt 1 converged.
  Exactly ONE `changed`: `openrouter.env` raw slot — pre-existing upstream
  drift (live file still holds the removed `sk-or-v1-e55…b810` key; HEAD vault
  now holds the removal comment). Not caused by this change; a real apply
  (that card's gate) rewrites it.
- Undeclared-file scan (verify-llm-keys logic, run directly on idc03): `{}` —
  the 4 declared slots skipped by relative path, `keys.json` and `.bak-*`
  files correctly ignored, zero codification gaps.
- Fleet re-sweep (read-only ssh, all 7 hosts): live subdir files exist ONLY on
  idc03 (`<lane>/backend.env` + `keys.json` + `.bak-*`); every other host has
  only `_attic-*`/`archive-*`/`from-*` quarantine dirs. Nothing else to declare.
- Rotation round-trip vault→host→restart: proven end-to-end by attempt 1
  (probe var add/remove via converge, ada-ha-ada restart, health 200 both ways;
  details in the job SSOT). Consumer restart logic unchanged — role still only
  restarts active units of changed slots.

## How to verify

```
scripts/ansible-run.sh playbooks/secrets-converge.yml --check --limit idc03
# expect: tony-ha/backend.env, ada-ha/backend.env, kk-ha/backend.env,
# michael-ha/backend.env -> mode=0600 vault_backed=True config_backed=True
scripts/ansible-run.sh playbooks/secrets-converge.yml --check -e secrets_apply=true --diff --limit idc03
# expect: changed=0 on env writes (openrouter.env raw slot may show changed=1 — upstream drift, see above)
```

## Residual / notes

- Lane `keys.json` files remain hand-managed raw stores (separate concern,
  noted in job SSOT). `_attic-*`/`archive-*`/`from-*` dirs stay undeclared.
- `openrouter.env` live-vs-vault drift on idc03 awaits a gated apply — belongs
  to the or-vault-dead-key-slots card's apply, not this one.
- Attempt-1 lesson that mattered: dispatch checkpoint commits can fail silently
  — always `git status` before ending; uncommitted work = failed dispatch.

lessons:
- When porting vault.yml changes across re-encrypted bases, merge at the DECRYPTED-text level (preserves !vault/!unsafe tags) and re-encrypt — never PyYAML round-trip.
- `secrets-converge --check -e secrets_apply=true --diff` is the zero-write way to prove rendered content == live (copy reports changed only on real drift).
- verify-llm-keys' undeclared scan can be exercised standalone over ssh with the declared-slot list — validates the walk without spending probe API calls.
- find|grep sweeps over ~/.config/secrets must filter on path COMPONENTS, not the full path — every path contains '.config' so a `\.` exclusion silently empties results.
- Dispatch worktrees share the main repo's .git — no per-worktree hooks fired, but chaba-role is also absent; commits on the dispatch branch are the merge-sweep contract.
