# Dispatch outcome — or-vault-dead-key-slots-idc02-idc03

Card: `or-vault-dead-key-slots-idc02-idc03` (SEC-1746), dispatch
25691205-073426 on tony-dell, 2026-12-05.

## Decision

**Tombstone, not re-key.** Both `host_vars/{idc02,idc03}/vault.yml`
`secrets_vault.openrouter.env` slots held the deleted ocb temp key
`sk-or-v1-e55…b810` (fp 7c41d550). Fleet fp 1a80999d was NOT copied in:
post-LiteLLM-revert (93d7de5) no consumer needs a raw OR key in
`openrouter.env` — idc03's fleet key lives in `litellm.env`, idc02 has
`consumers=[]`, and idc03's only declared consumer (`ada-embed-bench.service`)
reads a retired route.

## What changed (commit f2b266fbff7 on dispatch/25691205-073426-…)

- `ansible/inventory/host_vars/idc03/vault.yml` + `idc02/vault.yml`:
  `openrouter.env` slot `vars.OPENROUTER_API_KEY` (dead …b810) →
  `content: !unsafe` tombstone comment (tony-dell 2026-11-25 precedent).
- `vars.yml` ×2: slot gains `format: raw`.
- `docs/ssot/infrastructure/ssot.secrets.yml`: tombstone slot notes +
  decision note under `openrouter-ada-safety`.
- `stacks/services/ada-scenario-runner/ada-embed-bench.service`: repo unit
  synced to live (live has a 2nd `EnvironmentFile=openrouter.env` the repo
  lacked — install.sh would have regressed it).
- `docs/ssot/jobs/infrastructure/2026-12-05-or-vault-dead-key-slots-tombstone.yml`:
  full decision/runbook trail.

## Live mutations (idc02, idc03 — outside worktree, documented)

- **idc02**: `~/.config/secrets/openrouter.env` held the dead key — a
  parallel dispatch's secrets-converge had resurrected it at 07:20 today
  (card premise "live file absent" was already stale). Replaced with the
  tombstone comment; dead file quarantined to
  `~/.config/secrets/_attic-20261205/openrouter.env.dead-b810`.
- **idc03**: `openrouter.env` was already comment-only (deliberate
  12-04 emptying); content synced to the vault tombstone text.

## Verified

- `ansible-vault view` both vaults — surgical diff, only the
  openrouter.env block changed; YAML parses.
- `scripts/ansible-run.sh playbooks/secrets-converge.yml --check --diff
  --limit 'idc02,idc03'` → 0 failed; both slots audit `mode=0600
  vault_backed=True`.
- idc02 live file is byte-identical to the vault-rendered content — next
  `secrets_apply` is a no-op there.

## embed-bench answer (card's open question)

ada-embed-bench does **not** need an OR key post-LiteLLM-revert:
production embeddings run `gemini-ollama-proxy` → LiteLLM gateway class
`embedding` (`OPENROUTER_PRIMARY=0`, no `OPENROUTER_API_KEY` in
mddb-gemini.env since 11-26). The bench still exit-1s weekly because
`embed-bench.py` hard-requires `GEMINI_API_KEY`+`OPENROUTER_API_KEY` —
root cause + fix posted on `timer-alert-idc03-ada-embed-bench`.

## Follow-ups filed

- SEC-1764 `tombstone-remaining-openrouter-env-vault-cc7130` — mn01 +
  tony-macbook hold other OR keys in dormant openrouter.env slots;
  rotate-or-key.sh store-3 targets the wrong env file.

lessons:
- Card premise "idc02 live file absent" was stale within hours — a parallel dispatch's secrets-converge apply resurrected the dead vault key live at 07:20; always re-verify live state at run time, not card-write time.
- ansible-vault encrypt rewrites every ciphertext line — verify vault edits by diffing the DECRYPTED plaintext before/after, not the git diff.
- tony-dell's openrouter.env tombstone (format:raw + !unsafe comment content) is the house pattern for retired secret slots — converge then maintains a self-documenting comment file instead of resurrecting keys.
- Live systemd units drift from stacks/ unit files — idc03 ada-embed-bench.service had an extra EnvironmentFile live; check `systemctl --user cat` on the host before trusting repo units.
