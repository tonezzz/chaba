# Dispatch outcome — tombstone-remaining-openrouter-env-vault-cc7130

Card: `tombstone-remaining-openrouter-env-vault-cc7130` (SEC-1764)
Host: mn01 worktree `dispatch/20261205-192121-audit-live-config-secrets-open`
Job trail: `docs/ssot/jobs/infrastructure/2026-12-05-or-vault-mn01-macbook-tombstone.yml`

## Audit result (fp = sha256[:8] of token, key-watch convention)

| host | slot | live fp | vault fp | OR status | consumers |
|------|------|---------|----------|-----------|-----------|
| mn01 | openrouter.env | eea8dade (sk-or-v1-25c…ba3d) | eea8dade | **VALID** — auth/key 200, $1 cap, $0.006 spent | [] proven |
| tony-macbook | openrouter.env | 9c0e947b (sk-or-v1-e2c…5528) | 9c0e947b | **DEAD** — auth/key 401 "User not found" | [] proven |

Consumers=[] proven on both hosts: no systemd unit EnvironmentFile refs,
0 `openrouter.ai` hits in 7d of `journalctl --user`, no cron/script refs.
key-watch indeed does not probe these slots (only or-tony-omen + or-idc03).

Notable findings:
- mn01's `ada-ha-tony.env` vault slot carries the SAME …ba3d key — the
  openrouter.env file is a staging file (its own header says "append to
  ada-ha-tony.env"); tombstoning it does not orphan the credential, so no
  OR-side revocation was needed or done. Live ada-ha-tony.env also has a
  stale duplicate dead-…5528 line (line 17) shadowed by the live …ba3d
  (line 25); next converge rewrites it cleanly.
- tony-macbook's dead …5528 key existed ONLY in openrouter.env — after
  tombstone it exists nowhere on the host. (macbook has other unrelated
  OR keys in cline-or-key.txt / or-chaba-daily.env /
  devnest-branch-code-fable-202611.txt — different slots, out of scope,
  unmonitored by key-watch.)

## Changes (worktree, uncommitted→committed on dispatch branch, NOT pushed)

- `ansible/inventory/host_vars/mn01/vault.yml` + `tony-macbook/vault.yml`:
  `secrets_vault.openrouter.env` vars→`content: !unsafe` tombstone comment
  (edited via decrypt→surgical-replace→encrypt round-trip on tony-dell,
  which holds the vault password; decrypted temp files shredded).
- `ansible/inventory/host_vars/{mn01,tony-macbook}/vars.yml`: slot gains
  `format: raw` (precedent).
- `scripts/ops/rotate-or-key.sh`: store-3 `IDC03_ENV` mddb-gemini.env →
  litellm.env — repo had drifted stale vs the 2026-11-26
  deploy-rotate-or-key.yml repoint; file now byte-identical to deployed
  `~/.local/bin/rotate-or-key` on tony-dell (md5 dea30934…). Store-1
  (tombstoned tony-dell openrouter.env) remains stale — SEC-1733 scope.
- `docs/ssot/infrastructure/ssot.secrets.yml`: decision note + slot entries.
- Job file + this outcome.

## Live mutations (per card spec, consumers=[] so no restarts)

- mn01 `~/.config/secrets/openrouter.env` → tombstone comment (0600);
  old file quarantined `_attic-20261205/openrouter.env.live-eea8dade`.
- tony-macbook same → `_attic-20261205/openrouter.env.dead-9c0e947b`.

## Verification

- Live sha256 == vault-rendered content sha256 on both hosts
  (mn01 6c0bf62a…, macbook 792871d6…) → converge apply is a no-op.
- `secrets-converge.yml --check --diff --limit 'mn01,tony-macbook'` run
  from tony-dell against this worktree's ansible/: 0 failed, 0
  unreachable; `openrouter.env -> mode=0600 vault_backed=True
  consumers=none` on both.
- Decrypted-vault diff confirmed ONLY the openrouter.env block changed.

## Flag for next sweep (not mine to delete)

- tony-dell `/tmp/` holds world-readable (644) decrypted vault files from
  earlier dispatches today (`idc02-vault-dec.yml`, `idc03-vault-dec.yml`,
  `*-new-dec.yml`, `td-vault-plain.yml`, `tony-dell-vault.yml.bak`,
  `vault-*.py`, `vault-pw`) plus fresh `/tmp/vault-fix-190321.py` (19:26 —
  possibly an active session; left untouched). Recommend a hygiene card.

lessons:
- mn01 lacks ansible + vault password — vault.yml edits round-trip through tony-dell; shred decrypted /tmp copies on the controller afterwards.
- Dead OR keys can hide as shadowed duplicate lines in another env file (mn01 ada-ha-tony.env had dead …5528 on line 17 under live …ba3d on line 25) — grep every sk-or-v1 occurrence per file.
- Deployed ~/.local/bin/rotate-or-key was already repointed to litellm.env on 2026-11-26; the repo script had drifted — sync repo to deployed when they diverge.
