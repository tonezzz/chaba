# Dispatch outcome — kkmac-ollama-04017-upgrade (attempt 3, 2026-12-05 ~16:55, mn01)

## Result: still BLOCKED on KK — no upgrade possible this run

kk-mac remains offline on the tailnet: `tailscale status` shows
"offline, last seen 19h ago", `ping 100.108.217.17` 100% loss,
`curl http://100.108.217.17:11434/api/version` silent. The Ollama
upgrade needs KK's sudo on the machine itself (LaunchDaemon kickstart),
and SSH key seeding for `kkkakk@kk-mac` is still pending KK sign-off, so
there is no remote path. kk-mac is a member device that sleeps without
warning (runbook `docs/kb/kkmac-ollama-lane.md`).

## What changed

- `docs/kb/kkmac-ollama-lane.md` — added a dated recheck log under the
  "Ollama >=0.40.17 upgrade" status block recording all three dispatch
  attempts (08:30, 13:10, 16:50 — all offline).
- Card comms: posted progress entry to `kkmac-ollama-04017-upgrade`.

## State of prep (all already on master — nothing left to write)

- `scripts/ops/kk-mac-ollama-upgrade.sh` (commit 66129610a / PR #312):
  idempotent `preflight upgrade plist-env restart verify` + optional
  gated `parallel-env`. Only `restart` needs KK sudo.
- Runbook section with exact KK commands and the
  `OLLAMA_NUM_PARALLEL` decision (unset = MLX auto-pick since 0.40.17).
- Bench tool ready: `scripts/bench/ollama-parallel-probe.py --base-url
  http://100.108.217.17:11434`; lane default `qwen3:8b` ~60 tok/s warm.
- `0.0.0.0` bind question stays on card `kkmac-ollama-durable-bind`.

## When KK is at the machine

```bash
ssh -t kkkakk@kk-mac 'bash -s' < scripts/ops/kk-mac-ollama-upgrade.sh \
  preflight upgrade plist-env restart verify
# optional explicit slots (KK's call):
PARALLEL_ENV_APPROVED=1 bash scripts/ops/kk-mac-ollama-upgrade.sh \
  parallel-env restart verify
```

Then bench before/after per card spec.

## Verify

- `git log` on this dispatch branch shows the runbook recheck commit.
- `curl http://100.108.217.17:11434/api/version` once kk-mac is awake —
  should report >=0.40.17 after the upgrade+restart.

lessons:
- kk-mac can be offline >19h; three dispatch attempts in one day all
  found it asleep — recheck `tailscale status` last-seen before burning
  another attempt, and prefer parking the card until KK confirms
  availability.
- The board request "can KK run it when available?" was answered with
  the generic "answer" option (action=none) — it resolves the request
  without conveying availability; ask for a concrete yes/no-window
  instead, or just park via the `hold` option.
