# Dispatch outcome — secrets-converge-apply-is-not-a-clean-no-209bfd (SEC-1842)

Attempt 2. Goal: make `secrets-converge.yml -e secrets_apply=true --limit idc03,idc02`
a clean no-op by resolving live/vault secrets drift.

## What happened

- Re-ran the drift audit at session start: most card-predicted drift was already
  gone (gemini rekey aligned, plesk-cargo raw aligned, hotmail rotating var
  preserved by SEC-1801 design). Two real drifts remained:
  - **idc03 `ktb.txt` MISSING-LIVE** — resolved externally during this session:
    a secrets-converge apply ran ~19:23–19:28 (ansible controller on idc02,
    targets idc02+idc03; journal shows stat→slurp→copy→systemd restarts of the
    ada-* consumers on idc03). ktb.txt now exists mode 600.
  - **idc02 `litellm-keys.env` LIVE-ONLY-KEY `LITELLM_KEY_DEVNEST` +
    `LITELLM_KEY_OCB`** — true secrets (LiteLLM virtual keys for devnest/opencode
    lanes). The 19:24 run did NOT rewrite the live file (mtime stayed
    2026-12-05 07:22, all 5 keys still present — no values lost).
- Fix: copied both values live→`ansible/inventory/host_vars/idc02/vault.yml`
  under `secrets_vault['litellm-keys.env'].vars` (values never printed;
  file re-encrypted with ansible-vault, matching the file's plain-scalar
  convention).

## Result — verified clean

- `secrets-converge.yml --limit idc02 -e secrets_apply=true --check` → `changed=0`
- `secrets-converge.yml --limit idc03 -e secrets_apply=true --check` → `changed=0`
- `scripts/secrets-drift-audit.py idc03 idc02` → idc03: 57 slots 0 drifted;
  idc02: 29 slots 0 drifted
- idc03 post-apply consumers (ada-ha-tony, ada-line-relay, ada-tg-relay,
  ada-ha-ada, ada-kk, ada-tg-relay-kk, ada-ai-kraut) all `active`.
  embed-lane-news (timeout 19:03) and gemini-wallet-watch failures predate
  the apply — unrelated.

## Commits (dispatch branch)

- `6866d8f3dcf` secrets: vault idc02 litellm-keys.env DEVNEST+OCB keys (SEC-1842)
- `8467548ba38` scripts: promote secrets-drift-audit (SEC-1842)
- plus this outcome + job file commit

## How to verify

```
cd ansible && ansible-playbook -i inventory/hosts.yml playbooks/secrets-converge.yml \
  --limit idc03,idc02 -e secrets_apply=true --check   # expect changed=0
python3 scripts/secrets-drift-audit.py idc03 idc02    # expect 0 drifted both
```

Trail: `docs/ssot/jobs/infrastructure/2026-12-05-secrets-converge-drift-zero-idc02-idc03.yml`

lessons:
- A converge apply can be triggered by another session mid-audit — re-stat live
  files before assuming MISSING-LIVE drift is still actionable.
- `--check` with `secrets_apply=true` is the authoritative clean-no-op proof;
  per-key hash audit is the faster triage lens.
- idc02 litellm-keys.env live-only keys were recovered into vault BEFORE any
  apply could drop them — check live mtimes first; the feared drop never happened.
