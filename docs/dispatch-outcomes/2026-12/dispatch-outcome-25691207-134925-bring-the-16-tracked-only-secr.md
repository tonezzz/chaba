# Dispatch outcome — secrets-tracked-only-vault-backing (SEC-1936)

## What I found

The repo-side migration was **already merged to master** before this
dispatch ran: commits `4840a7ce` (restore 13 clobbered slots), `84caec3d`
(vault+config backing for 17 tracked-only slots), `4163f9c7` (drop stale
tracked-only notes) + `485f6194` (pre-commit secrets_slots regression
guard), all landed ~13:06–14:02 +0700 today. Card was queued at 13:47 and
routed here as `task_class=verify_only`, so this run verified end-state,
completed the apply step, and updated SSOT.

## Verification performed (names/hashes only — no secret values anywhere)

- **Coverage census**: slots minus `secrets_config` keys minus
  `secrets_vault` keys = **0 tracked-only slots on all 7 hosts** (vault
  decrypted in-memory via `ansible-vault view` + `yaml.compose` —
  `!unsafe`-tag-safe, values never emitted).
- **`secrets-converge --check -e secrets_apply=true`** on
  con01,idc02,idc03,tony-dell: every formerly tracked-only slot audits
  `vault_backed=True`, files mode 0600, zero MISSING.
- **Ansible-native render-vs-live sha256 probe** (role template verbatim
  via `lookup('template')` + `stat checksum_algorithm=sha256`): 13/17
  byte-exact including all 8 raw slots (4× `<lane>/keys.json`,
  ada-google-photos-token.json, 3× ansible-vault-password). 4 cosmetic
  env drifts: idc03 `trade-api.env`+`yomi-api.env`, tony-dell
  `authelia.env`+`authelia-login.env` — key-fingerprint diff proved
  identical KEY→value sets (sort order/comments only).
- **Watch items resolved**: `gemini-api-key.env` on con01 is NOT a stray
  duplicate — it's a fleet-standard slot (real file on 4 hosts, symlink
  on idc02); backing was correct. `ansible-vault-password` files are
  backed as raw vault content, matching the other hosts' existing model.
  JSON slots needed no new role support — `format: raw` + vault
  `content` already handles them.

## Apply + consumer verification

- Scoped apply `--limit idc03,tony-dell -e secrets_apply=true`: rewrote
  the 4 drifted files to canonical render; post-check **changed=0** on
  both hosts.
- `trade-api.service` + `yomi-api.service` on idc03 restarted by the
  role's consumer logic — verified `active`/`running` after restart.
  authelia.container consumers aren't systemd units → no restart
  triggered (running container unaffected; values identical anyway).
- idc02 **deliberately not applied** — see finding below.

## Finding filed: SEC-2047

idc02 has **real value-level drift** on two already-managed slots:
`litellm-keys.env` (7 live-only keys — LITELLM_KEY_{ADA_DEV,CLINE,
EVAL_JUDGE,KK,MDDB,MICHAEL}, LITELLM_URL — plus LITELLM_KEY_BENCH value
diff) and `cloudflare.env` (live-only CF_API_WORKER_TOKEN). A converge
apply on idc02 would delete them. Carded as
`idc02-secrets-drift-litellm-keys-env-clo-a17ef1` (SEC-2047, high) and
documented in ssot.secrets.yml — do NOT `secrets_apply` idc02 until
reconciled.

## Deliverables

- `docs/ssot/infrastructure/ssot.secrets.yml` — coverage paragraph updated
  (17-slot migration recorded, stale keys.json claim corrected, idc02
  open drift documented).
- `docs/ssot/jobs/security/2026-12-07-secrets-tracked-only-vault-backing.yml`
  — full job trail.
- Card comms posted at each step; SEC-2047 filed for the idc02 drift.

## How to verify

```
cd ansible
ansible-playbook --check -e secrets_apply=true \
  --limit con01,idc02,idc03,tony-dell playbooks/secrets-converge.yml
# expect: idc03+tony-dell+con01 changed=0; idc02 changed=2 (known SEC-2047 drift)
systemctl --user is-active trade-api.service yomi-api.service   # on idc03
```

lessons:
- ansible.cfg `[privilege_escalation] become=True` is global — ad-hoc
  probe playbooks MUST set `become: false` or facts/tasks run as root and
  `secrets_dir` resolves to `/root/.config/secrets` (wrong/empty).
- `lookup('template', ...)` takes `template_vars=` not `variables=` —
  `variables` is ansible's reserved host-vars param ("multiple values for
  keyword argument" error otherwise).
- `no_log` on secrets-role write tasks censors item names even with
  `loop_control.label` — to identify WHICH slots drift, hash-compare
  render-vs-live per slot (`stat checksum_algorithm=sha256` +
  `template` lookup `| hash('sha256')`).
- `.dispatch-scratch/` in this repo is a TRACKED directory from prior
  sessions — never `rm -rf` it; verify `git status` before deleting
  anything that looks like scratch.
- Play vars that self-reference (`x: '{{ x | default(...) }}'`) cause
  "Recursive loop detected in template".
