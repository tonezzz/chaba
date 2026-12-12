# Dispatch outcome — secrets-subdir-env-vault-gap (SEC-1647)

Date: 2026-12-05 · Worktree: dispatch-wt-20261205-070915-gap-found-2026-12-02-during-ge · Host scope: idc03 (+ read-only fleet sweep)

## What changed

`secrets_slots` now supports secrets_dir-relative path names (e.g.
`tony-ha/backend.env`). The four per-lane HA secret stores on idc03 — the
files 9+ units read via `EnvironmentFile` — are declared, vault-backed, and
under converge:

- `ansible/roles/secrets/tasks/main.yml` — slot-name validation permits
  `/`-relative paths (rejects `..`, absolute paths, empty segments); strict
  charset check applies only to names containing `/` so legacy flat names
  are untouched. New task creates each unique parent dir mode 0700 on apply;
  files still land 0600.
- `ansible/inventory/host_vars/idc03/vars.yml` — 4 new slots with consumer
  lists: `tony-ha/backend.env` (9 consumers), `ada-ha/backend.env`
  (ada-ha-ada), `kk-ha/backend.env` (ada-kk, ada-tg-relay-kk),
  `michael-ha/backend.env` (ada-ai-kraut, ada-tg-relay-mn).
- `idc03/secrets-config.yml` + `idc03/vault.yml` — every live key
  classified: secrets → `secrets_vault[slot].vars`, non-secret flags →
  `secrets_config[slot].vars` (SEC-1658 split preserved). Key counts
  61/31/42/41; values never printed.
- `ansible/playbooks/verify-llm-keys.yml` — undeclared-file scan now walks
  subdirectories (skips `.`/`_`/`archive-`/`from-` dirs, `.bak` files) and
  matches declared slots by relative path.
- `docs/ssot/infrastructure/ssot.secrets.yml` — coverage note documents the
  relative-path feature; 3 stale "UNDECLARED hand-managed" references
  flipped to declared.
- `docs/ssot/jobs/security/2026-12-05-secrets-subdir-env-vault.yml` — job
  trail.

Fleet sweep result: live subdir env files exist ONLY on idc03. Other hosts
carry only `_attic-*`/`archive-*`/`from-*` quarantine dirs — deliberately
undeclared. Lane `keys.json` files were not declared (raw whole-file
secrets, separate concern — noted as residual in the job doc).

## Result / verification

- `secrets-converge --check --limit idc03`: all 4 slots audit
  `mode=0600 | vault_backed=True | config_backed=True`; 100% key-name
  coverage, zero undeclared live keys.
- Gated apply (`-e secrets_apply=true --limit idc03`): rewrote all 4 files
  0600 under 0700 dirs; semantic diff vs pre-apply snapshot = **zero value
  differences**; only changed slots' active consumer units restarted.
- All HA lanes healthy post-converge (8002/8006/8007 → 200; 8003 ~35s
  startup then listening). `ada-embed-bench.service` failure was
  pre-existing (06:00, before the 07:37 converge).
- Rotation round-trip proven: added `ADA_CONVERGE_PROBE` to
  `secrets_vault['ada-ha/backend.env'].vars` → converge → var in live file →
  ada-ha-ada restarted → :8006 health 200 → removed probe → converge → var
  gone (31 keys) → service restarted → health 200. No manual host edits.
- Post-cleanup `--check`: changed=0. `verify-llm-keys.yml --limit idc03`
  ran clean — new slots probed as declared, no `undeclared:` false
  positives on `keys.json`.

## Incidental finding (pre-existing, not caused by this change)

`verify-llm-keys` shows `OPENROUTER_API_KEY` fp `…75b810` returns **401
(invalid)** in `openrouter.env` AND all four `*/backend.env` slots — a dead
key fleet-wide on idc03. Value was preserved verbatim (zero-diff converge),
so this predates the work; worth a rotation card if OpenRouter lanes matter.

## How to verify

```
scripts/ansible-run.sh playbooks/secrets-converge.yml --check --limit idc03
# expect: tony-ha/backend.env, ada-ha/backend.env, kk-ha/backend.env,
# michael-ha/backend.env all mode=0600 vault_backed=True config_backed=True
scripts/ansible-run.sh playbooks/verify-llm-keys.yml --limit idc03
```

Untracked scratch scripts left in worktree root as method evidence (print
names/fingerprints only, never values): `scratch-subdir-secrets.py`
(classifier), `scratch-build-slots.py` (vault/config builder),
`scratch-vault-probe.py` (probe add/remove — used for the round-trip test).

lessons:
- secrets_slots names double as secrets_vault/secrets_config mapping keys — a '/' in the name is fine for ansible but vault-edit tooling must key on the full relative path.
- converge restarts ONLY active consumer units; all-inactive consumers mean the file updates silently with no restart — check the is-active task output.
- ADA voice lanes take ~20-35s to bind their port after restart; a single immediate curl returns 000 — probe with retries.
- openrouter.env showed a one-off second-converge rewrite (likely external drift between runs); follow-up --check converged to changed=0 — watch for a recurring writer if it reappears.
