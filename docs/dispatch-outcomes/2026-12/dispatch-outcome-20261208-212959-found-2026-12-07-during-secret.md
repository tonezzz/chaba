# Dispatch outcome — idc02 secrets drift: litellm-keys.env + cloudflare.env (SEC-2047)

Card: `idc02-secrets-drift-litellm-keys-env-clo-a17ef1`
Host: mn01 worktree `dispatch/20261208-212959-found-2026-12-07-during-secret`
Commit: `7fd7144279a` (dispatch branch, NOT pushed — per dispatch rules)
Job trail: `docs/ssot/jobs/security/2026-12-08-idc02-litellm-keys-cloudflare-vault-reconcile.yml`

## Verdict per key — all live-wins, vault brought to canonical

Method: sha256 fingerprints only, values never printed. Live fps pulled on
idc02 over ssh; effective vault+config fps fleet-wide via a throwaway
ansible playbook on tony-dell (`hash('sha256')` per var — auto-decrypts
`!vault` scalars).

**litellm-keys.env (idc02)** — live 10 keys are fingerprint-IDENTICAL to
idc03's vault (the canonical store; idc03 was gateway host before the
2026-12-06 move to idc02, MEM-1879): ADA, ADA_DEV, BENCH, CHABA, CLINE,
EVAL_JUDGE, KK, MDDB, MICHAEL, LITELLM_URL. idc02's vault was stale —
written by SEC-1936 against the pre-move 3-key file — and its BENCH
(fp 32710475…) is an outdated value; canonical BENCH fp 50d12eaf… is what
idc02-live, idc03-vault, tony-dell-vault and tony-macbook-vault all carry.

**cloudflare.env (idc02)** — live CF_API_WORKER_TOKEN fp 57d762a0… matches
idc03 vault AND tony-omen vault. Added to idc02 vault.

DEVNEST/OCB keys vaulted into idc02 on 2026-12-05 are absent from BOTH
current live and vault — consistently retired, no action. CF_API_TOKEN
legitimately differs per host pair — untouched.

## Changes (commit 7fd7144279a)

- `ansible/inventory/host_vars/idc02/vault.yml` —
  `secrets_vault['litellm-keys.env'].vars` rewritten to the canonical
  10-key set (sourced from idc03 vault, fp-verified == idc02 live);
  `secrets_vault['cloudflare.env'].vars` gained CF_API_WORKER_TOKEN.
  Surgical decrypt→splice→encrypt on tony-dell; whole-file ciphertext
  re-encrypted (expected full-file diff).
- `docs/ssot/infrastructure/ssot.secrets.yml` — dated addendum on the
  ANSIBLE SECRETS-ROLE COVERAGE paragraph.
- `docs/ssot/jobs/security/2026-12-08-idc02-litellm-keys-cloudflare-vault-reconcile.yml`
  — full method/verification trail.

## Live mutations

NONE. Live files on idc02 untouched — vault was brought to live, so zero
consumer impact, no restarts needed. `secrets_apply --limit idc02` is now
safe (verified no-op) but was NOT run, per card.

## Verification

- `ansible-playbook --check --diff -e secrets_apply=true --limit idc02
  playbooks/secrets-converge.yml` from tony-dell against this worktree's
  ansible/ tree (`/tmp/secdiff-a17ef1`): **changed=0, failed=0,
  unreachable=0** across all 29 declared slots — rendered == live.
- Post-edit re-fingerprint: all 12 written vars hash-match pre-edit live
  fingerprints.
- Worktree vault.yml sha256 == the copy verified by the playbook run.

## Hygiene note

Shredded `/tmp/vault-edit-llmkeys.py` on tony-dell — a leftover from the
2026-12-05 dispatch containing plaintext LITELLM_KEY_CHABA (+ retired
DEVNEST/OCB), world-readable. My own decrypted temp files also shredded;
`/tmp/secdiff-a17ef1/` holds only encrypted vaults + scripts (no secrets).

## How to verify

```
# on tony-dell, from a checkout containing this commit:
cd ansible && ansible-playbook --check --diff -e secrets_apply=true \
  --limit idc02 playbooks/secrets-converge.yml   # expect changed=0
```

lessons:
- Gateway-host moves silently stale per-host vault slots — re-run the render-vs-live fingerprint probe after any host-role migration (litellm moved idc03→idc02 2026-12-06; idc02 vault kept the 3-key pre-move set).
- Ansible `hash('sha256')` filter over `secrets_vault[slot].vars`/`secrets_config` hostvars gives effective-value fingerprints fleet-wide without printing secrets — handles `!vault` scalars transparently.
- mn01 has no ansible/vault-password — vault.yml edits round-trip through tony-dell (decrypt→splice→encrypt); always shred decrypted /tmp copies and check for plaintext-key leftovers from prior dispatches.
- `ansible-inventory --list` dumps DECRYPTED hostvars including become passwords — never run it for debugging; use targeted debug/hash playbooks instead.
