# Dispatch outcome — gemini-wallet-watch-probes-only-paid-key

## What changed

`scripts/ada/gemini-wallet-watch.py` — the `--key-var`-less default is now
`DEFAULT_KEY_VARS = [GEMINI_API_KEY_PAID, GEMINI_API_KEY_TONY,
GEMINI_API_KEY_KK, GEMINI_API_KEY_MICHAEL]` (was `[GEMINI_API_KEY_PAID]`
only). `GEMINI_API_KEY_FREE` stays opt-in via `--key-var` (free tier is a
dev lane covered by ada-live-canary). Docstring usage + `--help` text
updated to match; `install.sh` header comment corrected ("PAID REST ping"
→ "per paid lane key").

`tests/ada/test_gemini_wallet_watch.py` — replaced
`test_default_var_is_paid` with two tests: default probes all paid lane
keys, and a missing lane key in the env file degrades to `no-key`
(no alert, exit 0). All 12 tests pass.

## Findings / corrections to the card premise

- The card said the unit "is rendered from ssot.jobs.yml". It is not —
  `gemini-wallet-watch` does not appear in `docs/ssot/infrastructure/
  ssot.jobs.yml` or the generated per-host job files. The unit is
  installed by `stacks/services/ada-live-canary/install.sh`, which
  `cp`s the stack unit files into `~/.config/systemd/user/`.
- The repo copy `stacks/services/ada-live-canary/gemini-wallet-watch.
  service` **already** passes all four `--key-var` flags (since the
  2026-10-16 multi-key change). So the live unit on idc03 is simply a
  stale pre-2026-10-16 install — it needs `install.sh` re-run (or a
  `systemctl --user daemon-reload` after copying), not an ssot.jobs.yml
  edit.
- With this fix, even a stale unit running bare `--env-file` now probes
  all four paid keys, so the gap is closed at the script layer
  regardless of which unit copy is live. Re-running install.sh on
  idc03 remains the clean fix for the unit file itself.
- No deploy/push performed (dispatch rules). Live idc03 still runs the
  old script until this merges and `~/CascadeProjects/chaba` syncs
  (chaba-repo-sync.timer) — or until install.sh is re-run there.

## How to verify

```
python3 -m unittest tests.ada.test_gemini_wallet_watch -v   # 12 tests OK
python3 scripts/ada/gemini-wallet-watch.py --env-file <env> --dry-run
# prints one line per key: PAID, TONY, KK, MICHAEL
```

On idc03 after merge+sync: `journalctl --user -u
gemini-wallet-watch.service` should show four `gemini-wallet-watch:`
lines per run; state file `~/.local/share/ada/gemini-wallet-watch.json`
should carry a `keys` entry per var.

lessons:
- gemini-wallet-watch unit is NOT rendered from ssot.jobs.yml — it is
  cp-installed by stacks/services/ada-live-canary/install.sh; the repo
  unit already had all four --key-var flags, so the idc03 gap was a
  stale live unit install, not a missing repo definition.
- Changing the script's no-flag default is the robust fix layer: it
  covers every caller (unit, manual runs, future units) without relying
  on each unit file staying in sync.
