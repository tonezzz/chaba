# Dispatch outcome — secrets-converge-apply-is-not-a-clean-no-209bfd (SEC-1842)

## Result

`secrets-converge.yml --check -e secrets_apply=true` is now a verified
fleet-wide no-op: PLAY RECAP `changed=0` on all 7 secret hosts
(idc03, idc02, tony-dell, tony-omen, mn01, con01, tony-macbook —
251 slots), verified against post-merge state (origin/master +
this branch's vault edits in a scratch worktree). Key-level drift
audit: 0 drifted everywhere. `secrets_apply` is safe to run.

## What the card's "drift" actually was

Most listed items were false positives from a naive vault parser
(`yaml.safe_load` sees `!vault` encrypt_string scalars as ciphertext):
- GEMINI_API_KEY on idc03 gemini-api-key.env + idc02 chaba-paid.env —
  vault == live once ansible-native decryption is used.
- idc03 four `*-ha/backend.env` + hotmail-graph.env — resolved by the
  sibling dispatch's 19:24 apply + SEC-1801 rotating_vars preserve.
- idc02 plesk-cargo-maintenance-request.md — already raw-match (stale bullet).

## Real fixes applied

Repo (committed on this branch via checkpoint e0abdae2800):
- `ansible/inventory/host_vars/idc02/vault.yml` — added
  `LITELLM_KEY_DEVNEST` + `LITELLM_KEY_OCB` (live values, hash-verified)
  to `secrets_vault['litellm-keys.env'].vars` — live-wins; without this,
  converge's whole-file render would have dropped them.
- `ansible/inventory/host_vars/tony-omen/vault.yml` —
  `ada-ha-dev-keys.json` content := live (live token newer;
  `!unsafe` JSON scalar preserved).

Live hosts (values never printed; backups kept as `*.bak-<epoch>`):
- idc03 `ktb.txt` — created from vault content (13B, mode 600).
- tony-dell `ktb.txt` — rewritten to exact vault bytes (dropped stray
  trailing newline).
- mn01 — normalized key order in `ada-ha-michael.env`,
  `ada-ha-tony.env` (collapsed duplicate OPENROUTER_API_KEY, last-wins),
  `icloud-mcp.env`, `restic-fleet.env`, `ha-mn-ha-dev.env`;
  `~/.config/secrets` dir mode 0755→0700.
- tony-macbook — normalized `gemini-keys.template.env`.

## Key gotcha (in lessons + jobs doc)

Ansible `dictsort` is **case-insensitive** — it orders by the
lowercased key, so `_` (0x5F) sorts before letters. Python `sorted()`
on the raw keys gives a different order whenever `_`-vs-letter
comparisons matter (`HASS_TOKEN` vs `HA_LONG_LIVED_TOKEN`,
`GEMINI_API_KEYS` vs `GEMINI_API_KEY_2`). Normalizing live env files
with plain `sorted()` leaves `--check` permanently dirty. Use
`sorted(keys, key=str.lower)`.

## Handled elsewhere / not duplicated

- mn01+tony-macbook `openrouter.env` tombstones — sibling/ Tony commit
  `3192624877c` (SEC-1764) already tombstoned the vault slots to
  `format: raw` comments and replaced live files; my branch lacked it
  (112 commits behind master), which is why my first --check showed
  phantom drift there. Verified clean in the master+my-changes
  worktree.
- idc03 `*-ha/backend.env` live rewrites + consumer restarts at 19:24 —
  sibling dispatch; all 8 restarted units verified `active` after.

## How to verify

```
# key-level audit (hashes only, never prints values)
python3 /tmp/secrets-drift-audit.py idc03 idc02 tony-dell tony-omen mn01 con01 tony-macbook
# byte-exact ground truth
cd ansible && ansible-playbook -i inventory/hosts.yml \
  playbooks/secrets-converge.yml --check -e secrets_apply=true \
  --limit idc03,idc02,tony-dell,tony-omen,mn01,con01,tony-macbook
# expect: PLAY RECAP changed=0 on every host
```

Trail: `docs/ssot/jobs/ops/2026-12-05-secrets-converge-drift-clean.yml`.

## Follow-ups noted (not blocking)

- idc02 `litellm-keys.env` `consumers[]` doesn't list the devnest/ocb
  units — converge won't restart them on future changes.
- `scripts/secrets-vault-sync.py` only syncs `rotating_vars`;
  non-rotating drift still accumulates silently — candidate for a
  scheduled drift-audit job.

lessons:
- ansible `dictsort` sorts env keys case-insensitively (lowercased) — `_` beats letters; Python `sorted()` disagrees, so hand-normalized env files fail `--check` forever. Use `sorted(k, key=str.lower)`.
- Auditing vault.yml with `yaml.safe_load` treats `!vault` encrypt_string scalars as ciphertext → phantom VALUE-DIFFs (gemini/chaba-paid). Only ansible's DataLoader+VaultSecretsContext decrypts them.
- A dispatch worktree can be hundreds of commits behind master mid-task; sibling merges (e.g. openrouter tombstones) make local --check show phantom drift — verify against a scratch worktree of origin/master + your diff before declaring residual drift.
- Dispatch compaction checkpoints auto-commit working-tree changes (vault.yml included) — `git status` going clean mid-session does not mean work was lost.
- Whole-file env render drops undeclared live keys silently; live-only keys must be vaulted BEFORE any `secrets_apply`, and `consumers[]` gaps mean converge won't restart the units that need it.
