# Dispatch outcome — keywatch-or-tony-omen (2026-12-04)

## What was wrong

key-watch flagged `or-tony-omen`: `OPENROUTER_API_KEY` in
`tony-omen:~/.config/secrets/openrouter.env` returned HTTP 401
(masked `sk-or-…b810`). Investigation found **two** dead OR credentials on
omen, not one:

- `openrouter.env` held `sk-or-v1-e55…b810` — the throwaway `or-new-key`
  minted during the 2026-12-03/04 ocb openrouter→litellm incident and deleted
  via the OR management API the same day (card or-direct-bypass-leak-audit,
  comms 2026-12-04 10:08).
- `~/.openclaw/state/openclaw.sqlite` `authProfiles.store` →
  `openrouter:manual.key` held `sk-or-…76fb` — the rogue self-created key
  from the 2026-11-30 rotate-or-key bypass documented in SEC-1530.

The dedicated `tony-omen-openclaw-free` key from the 2026-11-25 fleet
consolidation no longer exists in the OR account (`/api/v1/keys` inventory).
The declared slot state (ssot.secrets.yml `openrouter-ada-safety`, and option
(b) of pending card SEC-1733) is the fleet key on omen — so the fix was a
sync, not a mint.

## What changed (all on tony-omen, verified live)

- `~/.config/secrets/openrouter.env` — `OPENROUTER_API_KEY` merged in place to
  the fleet key `idc03-litellm-fleet` (`sk-or-v1-ca7…8545`, fp `1a80999d`,
  $5/wk, no expiry). Backup: `openrouter.env.bak-20261204-185447`.
- `~/.openclaw/state/openclaw.sqlite` — `authProfiles.store` /
  `openrouter:manual.key` json_replace'd to the same key (1 row). Backup:
  `openclaw.sqlite.bak-20261204-185447`.
- `ghostroute-watcher.service` + `openclaw-gateway.service` restarted; both
  active, gateway listening on 127.0.0.1:18789.

Key material moved idc03→omen over ssh stdin only (fp asserted before
write); never in argv, logs, or the worktree.

## Verification

- Replicated key-watch probe on omen: both slots now fp `1a80999d`,
  `status: valid`, `limit_remaining` $4.999.
- e2e chat completion: HTTP 429 `free-models-per-day` (account free quota
  exhausted until ~07:00 ICT — documented non-auth failure), **not 401**.
- ghostroute-watcher state shows post-restart rotations with only
  error_404/rate-limit reasons — zero `error_401` (pre-restart log buffer
  showed a continuous 401 storm).
- idc02 secrets clean; mn01 holds a different VALID dedicated key; con01 has
  no OR keys. No other omen file declares OPENROUTER vars.

## How to verify

- `ssh tony-omen 'python3 /tmp/or-probe.py'` style probe, or simply wait for
  the next `or-key-watch.timer` run on idc03 — the card auto-closes on a
  clean probe.
- Job trail: `docs/ssot/jobs/infrastructure/2026-12-04-keywatch-or-tony-omen-or-key-sync.yml`

## Notes / open items

- SEC-1733 (`or-key-rotation-dell-slot`) remains the open decision on dell
  store-1; omen holding the fleet key matches declared SSOT slots.
- Backups left on omen for owner review.

lessons:
- key-watch masked suffix alone doesn't identify WHICH store is dead — probe every declared slot for the host; omen had TWO dead OR keys in different stores (env file + openclaw sqlite).
- ghostroute-watcher stdout is block-buffered to journald — its 401 storm only flushed to the journal on process stop; check `.ghostroute-watcher-state.json` mtime/content for live verdicts.
- OR /api/v1/chat/completions 429 free-models-per-day is the known daily-quota state (resets ~07:00 ICT), NOT a credential failure — /auth/key is the right liveness probe.
- The fleet OR key now lives ONLY in idc03 litellm.env; tony-omen-openclaw-free no longer exists in the OR account — "sync to fleet key" is the correct omen remediation, not minting.
