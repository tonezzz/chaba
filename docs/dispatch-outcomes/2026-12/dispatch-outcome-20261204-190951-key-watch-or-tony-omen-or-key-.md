# Dispatch outcome — keywatch-or-tony-omen (attempt 2)

## What happened

Attempt 1 (con01, ~18:55 ICT) fixed the host side and its runbook reached
master as
`docs/ssot/jobs/infrastructure/2026-12-04-keywatch-or-tony-omen-or-key-sync.yml`,
but its dispatch branch carried no commits, so merge-sweep failed the
verified gate ("branch head == base tip"). This run verified that fix
end-to-end and closed the one remaining hole: the ansible vault slot still
held the dead key.

## Verified state (all live-checked from idc02)

- `or-tony-omen` slot (`tony-omen:~/.config/secrets/openrouter.env
  OPENROUTER_API_KEY`): key-watch probe → **valid**, masked `sk-or-…8545`,
  fp `1a80999d`, label `sk-or-v1-ca7...545`, $5 limit, ~$5 remaining,
  `expires_at=null`. Judge: **ok**.
- `or-idc03` (litellm.env): same fp `1a80999d` → no `or-fp-drift`.
- `key-watch.py --dry-run --hosts tony-omen,idc03`: **0 alert / 0 warn**
  (single "unknown" = or-mgmt-key file absent on idc02 — canonical runner
  is idc03, expected).
- `openclaw.sqlite` `config_machine_state` full scan: exactly one `sk-or-*`
  value — fp `1a80999d` in `authProfiles.store`; rogue `…76fb` gone.
- omen `~/.config` walk: only live OR store is the fleet key; dead `…b810`
  survives only in deliberate `openrouter.env.bak-20261204-185447`.
- Consumers restarted post-fix: `ghostroute-watcher.service` +
  `openclaw-gateway.service` active since 18:55 ICT.

## What this run changed (committed)

1. `ansible/inventory/host_vars/tony-omen/vault.yml` —
   `secrets_vault.openrouter.env.vars.OPENROUTER_API_KEY` re-keyed dead
   `…b810` (fp 7c41d550) → fleet `…8545` (fp 1a80999d). Decrypt →
   block-scoped single-line replace → re-encrypt (default vault id);
   masked plaintext diff confirms nothing else changed. **Without this,
   the next `secrets-converge --limit tony-omen secrets_apply=true` would
   have silently restored the dead key** (role renders slots whole-file).
2. `docs/ssot/infrastructure/ssot.secrets.yml` — `openrouter-ada-safety`
   notes corrected: current fleet key is `idc03-litellm-fleet`
   `sk-or-v1-ca7…8545` (fp 1a80999d, no expiry, $5/wk), not the stale
   `sk-or-v1-74d…f6c` (exp 2026-12-23); added the 2026-12-04 incident note.
3. `docs/ssot/jobs/security/2026-12-04-keywatch-or-tony-omen.yml` — full
   incident/runbook record.

## Residuals (flagged, not fixed — out of scope / needs a decision)

- idc03 vault `openrouter.env` still holds dead `…b810`; live file was
  deliberately emptied today after the ocb revert. Converge apply would
  resurrect a dead key — correct end-state (fleet key vs keyless) is a
  decision for Tony.
- idc02 vault `openrouter.env` also holds `…b810` (dormant, consumers=[]).
- mn01 `openrouter.env`/`ada-ha-tony.env` hold `sk-or-v1-2…ba3d` —
  vault↔live consistent but outside key-watch's OR watchlist.

## How to verify

- `python3 scripts/ops/key-watch.py --dry-run --hosts tony-omen,idc03`
  → 0 alert / 0 warn for or-* slots.
- Card auto-closes on key-watch's next clean run (6h timer on idc03).
- `ansible-vault view host_vars/tony-omen/vault.yml` →
  openrouter.env key fp = `1a80999d`.

lessons:
- Host-side secret fixes are incomplete until the ansible vault slot is
  re-keyed too — secrets-converge renders slots whole-file from
  secrets_vault and silently reverts live edits. Check vault↔live fp
  parity, not just the live file.
- key-watch's or-* watchlist probes only env-file slots; the
  openclaw.sqlite authProfiles.store is "var-less, not probed" — rogue
  profiles there fail silently.
- Dispatches that fix state outside the repo still fail the merge-sweep
  verified gate (head == base) — always leave a committed trail.
- Vault whole-file re-encrypt diffs every ciphertext line; verify by
  decrypting old vs new and diffing masked plaintext.
