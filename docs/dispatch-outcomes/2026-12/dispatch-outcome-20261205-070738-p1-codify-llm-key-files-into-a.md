# dispatch-outcome — ansible-llm-key-inventory-verify-report (P1-residual + P2 + P3)

Card: `ansible-llm-key-inventory-verify-report` (SEC-1689). Worktree:
`dispatch-wt-20261205-070738-p1-codify-llm-key-files-into-a`, branch
`dispatch/20261205-070738-p1-codify-llm-key-files-into-a`. Not pushed.

## What changed

### P1 residual — expected-status assertions wired to SSOT
- `ansible/playbooks/verify-llm-keys.yml`: new `secrets_ssot` var +
  tasks `Load llm_probe_expect from ssot.secrets.yml` /
  `Merge expected probe statuses ('*' -> host -> llm_expect override)`;
  the assert task now loops `llm_expect_effective`. Probe-id → expected
  HTTP class map lives in `docs/ssot/infrastructure/ssot.secrets.yml`
  `llm_probe_expect:` (`'*'` fleet-wide, per-host overrides, ad-hoc
  `llm_expect` hostvar wins last). Missing SSOT file now fails loudly
  (no `errors='ignore'`).
- `docs/ssot/infrastructure/ssot.secrets.yml`: `llm_probe_expect`
  baseline captured from a live fleet run 2026-12-05 (idc03/idc02/
  tony-dell/tony-omen/con01). Only stable states asserted — free-tier
  Google keys flap 200↔429 so they carry no expectation. Paid Google
  keys asserted `billing-dead` (402) pending the card's P0 decision.
- `ansible/inventory/host_vars/con01/{vars,secrets-config}.yml` +
  `vault.yml`: added the `gemini-api-key.env` slot the fleet probe
  found as `undeclared:` (PR #290 missed it).

### P2 — DevNest/OpenChamber usage lanes
- `stacks/idc03/litellm/config.yaml`: comment header documents the
  lane→virtual-key→budget contract (devnest $20/30d, ocb $10/30d, ada
  $30/30d).
- `docs/ssot/infrastructure/ssot.llm-gateway.yml`: `devnest`/`ocb`
  added to `budgets.keys` prose + `key_contract`.
- Virtual keys `LITELLM_KEY_DEVNEST` (sk-…GXrTBQ) and `LITELLM_KEY_OCB`
  (sk-…8KvvPA) minted on idc03 LiteLLM with $20/$10 per-30d budgets;
  verified via `/key/list` and live `/v1/models` probes (200 ok).
- `litellm-keys.env` vault slots updated on idc02, idc03, tony-dell;
  new `litellm-ocb.env` slot (LITELLM_KEY+LITELLM_URL, consumer
  openchamber.service) added to idc02 + tony-dell host_vars + vaults.
  Live `~/.config/secrets/litellm-ocb.env` files already present on
  idc02/tony-dell.
- `scripts/board/runner-agent.py`: `action.llm_key_alias` whitelist
  extended with `DEVNEST`, `OCB`.
- `ansible/playbooks/tasks/ada-ocb-probe.yml`: `litellm_dropin` check
  accepts `litellm-ocb.env` OR `litellm-ada.env`.

### P3 — llm-usage-digest scheduled job
- `scripts/litellm/usage-digest.py` (new): LiteLLM SpendLogs joined to
  LiteLLM_VerificationToken for key_alias attribution + per-key
  budgets + proxy cap + read-only `/v1/models` probes per
  LITELLM_KEY_* (fingerprints only) → markdown digest POSTed to
  board-api `/report` slug `llm-usage-digest` (pull-model). psql via
  `podman exec litellm-db` on idc03; LITELLM_MASTER_KEY env covers the
  off-host API fallback. Self-test + live dry-run on idc03 verified
  ($65.49/7d; ocb/devnest alias attribution works — ocb already has
  spend rows).
- `docs/ssot/infrastructure/ssot.jobs.yml`: `llm-usage-digest` entry —
  host idc03, systemd dispatch, `on_calendar: *-*-* 07:20`, exec
  `usage-digest.py --days 1`, env_file `litellm.env`,
  `condition_path` on the script. Timer render/deploy happens through
  the normal jobs pipeline after merge (not deployed from this
  worktree).

## Verification
- `ansible-playbook --syntax-check` on verify-llm-keys.yml +
  secrets-converge.yml: clean (run on tony-dell controller).
- `verify-llm-keys.yml --limit idc03` live: 18 ok / 0 failed; all 40
  `llm_probe_expect` assertions pass incl. new DEVNEST/OCB keys at 200.
- `secrets-converge.yml --check --diff --limit
  con01:idc02:idc03:tony-dell`: `changed=0` on all four — vault/vars
  declarations converge with deployed `~/.config/secrets` state.
- All edited YAML files parse; decrypted vault.yml files syntax-checked
  on tony-dell.

## Notes / follow-ups
- tony-dell `vault.yml` was briefly corrupted mid-session (stray
  top-level `litellm-ocb.env` block inserted under
  `ansible_become_password`); repaired by re-inserting the slot under
  `secrets_vault` and re-encrypting. Backup of pre-fix vault left at
  `tony-dell:/tmp/tony-dell-vault.yml.bak`.
- idc02 `LITELLM_KEY_BENCH` fingerprint (…JG6nSA) differs from idc03's
  (…jNcj6A) — per-host key drift now visible in probe reports; not
  necessarily wrong (host-scoped keys) but worth a look.
- `openrouter.env` OPENROUTER_API_KEY (…75b810) is 401-invalid on
  idc03/idc02 — asserted `invalid` in ssot.secrets.yml.
- Paid Google upstreams remain 402 billing-dead; the P0 decision on
  this card is still open (see card comms).

lessons:
- playbook_dir-relative lookups need `../../docs/...` (playbook lives at ansible/playbooks/, docs at repo root) — `../docs` silently resolved to a nonexistent ansible/docs and errors='ignore' masked it as an empty expect map.
- Never hand-insert YAML blocks into ansible-vault files by line splicing at top level — verify decrypted output parses (yaml.compose tolerates !vault/!unsafe tags; safe_load does not) before re-encrypting.
- ansible-vault ciphertext diffs are huge/noisy; validate decrypted syntax on the controller (tony-dell has the vault password file) rather than the dispatch host.
