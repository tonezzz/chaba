# Dispatch outcome — env-key-set restart_units dead code (SEC-1841)

Card: env-key-set-yml-restart-units-is-dead-co-1c5706
Date: 2026-12-05

## What changed

`ansible/playbooks/env-key-set.yml` (commit 4c18f19571c on
`dispatch/20261205-190221-found-2026-12-05-during-ada-je`):

- "Unset env key" task now registers `env_unset_result` instead of
  sharing `env_line_result` with "Set env key". A skipped task still
  writes its (changed=false) result into the shared register var, which
  was the root cause: with `env_unset=false` the Unset task always
  overwrote the Set result, so `env_line_result.changed` could never be
  true and the whole restart_units block was dead code.
- New `set_fact` task computes `env_file_changed` =
  `env_line_result.changed OR env_unset_result.changed` (both defaulted
  false for probe/skip paths).
- "Check which consumer user units are active" and "Restart active user
  consumer units" now gate on `env_file_changed` instead of
  `env_line_result.changed`.
- Added a SEC-1841 comment at the set_fact explaining why the two
  registers must stay separate.

## Verification (live, card's verify condition)

mn01 has no ansible/vault-password, so the run went through tony-dell
(canonical controller) with a minimal throwaway inventory + the patched
playbook in /tmp — the repo checkout on tony-dell was NOT modified.

Scratch consumer: `~/.config/systemd/user/env-key-set-verify.service`
(`sleep infinity`), scratch env file
`~/.config/secrets/env-key-set-verify.env` (created via `env_create=true`).

1. Apply set `VERIFY_KEY=first`, `restart_units=env-key-set-verify.service`:
   Set env key changed → consumer-active check ran →
   `changed: [mn01] => (item=env-key-set-verify.service)` on restart;
   unit ActiveEnterTimestamp advanced 19:09:37 → 19:10:37 +07. PASS.
2. Same apply again (no change): Set reported ok → both restart tasks
   correctly skipped. PASS (no spurious restarts).
3. Apply `env_unset=true`: Unset changed → restart fired again.
   PASS (unset path also covered by env_file_changed).

`ansible-playbook --syntax-check` clean (ansible-core 2.22.1 venv on
mn01). All scratch artifacts removed: unit stopped+deleted,
daemon-reloaded, env file + .bak removed, /tmp dirs removed on both
hosts.

## Notes / follow-ups

- Until this merges and reaches the exec checkouts, the workaround from
  the card still applies: restart consumers via `unit-lifecycle.yml`
  after env-key-set applies.
- mn01 cannot run ansible playbooks itself (no ansible-core, no
  `~/.config/secrets/ansible-vault-password`) — fleet applies must go
  through tony-dell/idc02.

lessons:
- Ansible `register` is overwritten even when the task is skipped — never share one register var between mutually-exclusive set/unset tasks; combine via set_fact.
- mn01 has no ansible-core and no vault password file; live playbook verification must run from tony-dell (or idc02) — copy playbook + minimal inventory to /tmp there rather than dirtying the exec checkout.
- A `sleep infinity` scratch user unit + `env_create=true` scratch env file is a zero-risk way to verify restart_units gating end-to-end.
