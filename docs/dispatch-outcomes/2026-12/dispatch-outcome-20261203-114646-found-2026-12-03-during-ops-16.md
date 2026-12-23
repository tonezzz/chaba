# Dispatch outcome — secrets-slot-coverage-audit (2026-12-03)

## What was done

Audited all **241 `secrets_slots` entries across 7 hosts** (con01, idc02,
idc03, mn01, tony-dell, tony-macbook, tony-omen; kk-mac has no slots,
idc01 retired). Names only — no secret value was read into any artifact:

- Declared var names = `secrets_config` (plaintext `secrets-config.yml`)
  ∪ `secrets_vault[slot].vars` keys. Vault key names were extracted on the
  tony-dell controller via `ansible-vault view` piped through an in-memory
  YAML parse emitting only key names (vault YAML needed a SafeLoader
  `!unsafe` multi-constructor).
- Live key names per host via `grep -oE '^[A-Za-z_][A-Za-z0-9_]*='
  ~/.config/secrets/<slot> | sort -u` over ssh (con01 probed locally — it
  cannot ssh to itself).

## Findings

- **The card's verified case was stale.** tony-omen `ada-dev.env` (32 live
  keys) is now fully declared — 7 config + 25 vault vars, including the
  `ADA_JEV_URL` repoint. Resolved earlier by vault migration 9730db0f734
  and the SEC-1658 secrets-config split 73e7ee77719.
- **Exactly ONE partial slot fleet-wide:** con01 `chaba-paid.env` carried
  live `GEMINI_BASE_URL` undeclared anywhere. Added it (non-secret URL
  `http://100.102.134.91:4000`, matching the host's litellm-chaba.env) to
  `ansible/inventory/host_vars/con01/secrets-config.yml`.
- Post-fix verdicts: **167 fully-declared env slots, 74 raw-vault slots,
  0 partial / 0 undeclared-content / 0 missing-file.** Every file mode
  0600, every slot exists, `declared_not_live` = 0 — `secrets_apply` is a
  content no-op fleet-wide.
- `secrets_apply` was NOT run (card scope: audit + declaration only).

## Deliverables

- `docs/ssot/jobs/security/2026-12-03-secrets-slot-coverage-audit.yml` —
  job SSOT with methodology, per-host verdict counts, verification,
  lessons (tracked).
- `reports/secrets-slot-coverage-2026-12-03.md` — full per-slot table,
  241 rows (force-added; `reports/*` is gitignored).
- `docs/ssot/infrastructure/ssot.secrets.yml` — coverage note: all slots
  converge-managed; env-key-set stays the surgical path for non-slot files.
- `ansible/inventory/host_vars/con01/secrets-config.yml` — the one fix.

Committed on `dispatch/20261203-114646-found-2026-12-03-during-ops-16`
(31ace92912b); not pushed.

## How to verify

- `git show 31ace92912b` — the four files.
- Re-run the probe: per host
  `grep -oE '^[A-Za-z_][A-Za-z0-9_]*=' ~/.config/secrets/<slot> | sort -u`
  vs declared names; or `secrets-converge.yml --check --diff --limit <host>`
  on tony-dell (audit mode prints vault_backed/config_backed metadata).
- No `pipeline: ci` on the card — pipeline script not applicable.

lessons:
- The secrets-role coverage question has TWO declaration sources —
  secrets_config AND secrets_vault. Auditing only secrets-config.yml (as
  the card's verified case did) produces false 'undeclared' gaps.
- ansible-vault view output can be parsed for key NAMES safely in-memory;
  the vault YAML uses !unsafe tags — needs a SafeLoader multi-constructor.
- con01 cannot ssh to itself (no self-key); run the live-key probe locally
  when the audit host IS con01.
