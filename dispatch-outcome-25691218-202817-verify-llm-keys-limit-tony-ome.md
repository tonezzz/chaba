# dispatch outcome — llm-key-residuals-macbook-dead-itsa

Card: `llm-key-residuals-macbook-dead-itsa` — verify-llm-keys residual on tony-macbook, dead key fp `…ItTsXA`.

## What the key was

Vault slot contents on tony-dell (ansible-vault view of `host_vars/tony-macbook/vault.yml`) show both flagged slots — `ada-keys.env` and `tony-gem-yomi-free-TsXA.env` — held the **same** raw content: `AQ.Ab8RN6KK…ItTsXA`. The `AQ.` prefix is the new-format **Google AIStudio key** (not OpenRouter, not ciphertext — the playbook probes `AIza|AQ.` against generativelanguage.googleapis.com). Probe result `models=401(invalid) gen=401(invalid)` = dead Google key. Not a LiteLLM virtual key, not an OR key.

## Actions (PR #376 / SEC-1696 pattern)

Scope extension, documented: after removing the two named slots, the re-run still showed two more dead consumer-free slots on tony-macbook — `cline-or-key.txt` (OR `sk-or-v1-…7a70`, 401) and `or-chaba-daily.env` (OR `sk-or-v1-…f031`, 401). The card's DONE WHEN requires `verify-llm-keys --limit tony-macbook` clean, so all four were removed identically:

- `consumers=[]` verified live on tony-macbook (no systemd unit/env refs, no cron, no repo consumers).
- Fleet-vault sweep (all host_vars vaults decrypted on tony-dell): `…ItTsXA`, `…f031` exist nowhere else; `…7a70` also sits dead inside con01 `cline-kanban.env` var `CLINE_OR_KEY` — **left in place** (con01 outside this card's limit; that env slot has other live vars and possibly a consumer — flagged on the card).
- `vars.yml`: 4 `secrets_slots` entries dropped.
- `vault.yml`: 4 `secrets_vault` entries dropped, file re-encrypted (round-trip `ansible-vault view` verified, YAML parses, 33 slots remain).
- `ssot.secrets.yml`: 4 auto-declared catalog entries dropped (`catalog-ada-keys-env`, `catalog-tony-gem-yomi-free-tsxa-env`, `catalog-cline-or-key-txt`, `catalog-or-chaba-daily-env`).
- Live files deleted on tony-macbook: `~/.config/secrets/{ada-keys.env, tony-gem-yomi-free-TsXA.env, cline-or-key.txt, or-chaba-daily.env}`.

Commit `172a0120d0f` on `dispatch/25691218-202817-verify-llm-keys-limit-tony-ome` (pre-commit needed `CHABA_ALLOW_SLOT_REMOVAL=1` — intentional slot deletions, hook's documented escape).

## Verification

`ansible-playbook playbooks/verify-llm-keys.yml --limit tony-macbook` — fully clean:

- 7 LiteLLM virtual keys → `/v1/models` 200 ok
- 9 Google keys → models 200 ok / gen 200 ok or 429 capped (capped = live key rate-limited, not dead)
- 0 OpenRouter probes remaining, 0 undeclared-file findings, 0 invalid/401

## Residual noted (not actioned)

con01 `cline-kanban.env` still carries the dead OR key `…7a70` as `CLINE_OR_KEY` — same key just removed from macbook. If the cline-kanban consumer on con01 matters it needs a re-mint, not just deletion; left for a follow-up card.

lessons:
- `AQ.`-prefixed secrets are live-format Google AIStudio keys, not vault ciphertext — verify-llm-keys probes them directly; a 401 on both `models` and `gen` means dead-and-removable when consumers=[].
- verify-llm-keys "clean" done-when can hide sibling dead keys: the ItTsXA report was scoped, but the same run surfaced two more dead OR slots — always re-run the full host probe after edits before declaring clean.
- ansible.cfg lives in `ansible/` — run `ansible-vault` from `ansible/` (or set ANSIBLE_CONFIG) or it prompts for a password and fails with EOFError.
- ssot.secrets.yml titles contain literal `\u2014` escape text — edit strings must match the raw bytes, not a rendered em-dash.
- Pre-commit blocks secrets_slots removals (SEC-1936 stale-file guard); intentional removals need `CHABA_ALLOW_SLOT_REMOVAL=1`.
