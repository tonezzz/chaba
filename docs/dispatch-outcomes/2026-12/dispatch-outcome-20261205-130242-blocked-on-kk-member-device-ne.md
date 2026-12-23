# dispatch-outcome — kkmac-ollama-04017-upgrade (attempt 2/2)

## Result

Still **BLOCKED on KK** — kk-mac remains offline on the tailnet. Verified
live at ~13:05 ICT 2026-12-05:

- `ping 100.108.217.17` → 100% packet loss
- `curl http://100.108.217.17:11434/api/version` → no answer
- `ssh kkkakk@kk-mac` → connection timed out

No remote action is possible; the LaunchDaemon restart needs KK's sudo
anyway, and SSH key seeding for `kkkakk@kk-mac` is still pending KK
sign-off.

## What changed (this worktree)

- `docs/kb/kkmac-ollama-lane.md` — added an "Ollama >=0.40.17 upgrade"
  section: current state (0.40.8, Homebrew, `net.adanest.ollama`
  LaunchDaemon), why >=0.40.17 matters (MLX auto-parallel,
  ollama/ollama#17280), the exact commands KK runs when available
  (`scripts/ops/kk-mac-ollama-upgrade.sh preflight upgrade plist-env
  restart verify`, optional gated `parallel-env` step), bench command
  (`scripts/bench/ollama-parallel-probe.py --base-url
  http://100.108.217.17:11434`, `qwen3:8b` lane default ~60 tok/s warm),
  and the explicit note that the `0.0.0.0` bind question stays on card
  `kkmac-ollama-durable-bind`.

## State of prep (all already on master)

- `scripts/ops/kk-mac-ollama-upgrade.sh` (merged via PR #312,
  squash 66129610) — idempotent preflight/upgrade/plist-env/restart/
  verify/parallel-env steps; only `restart` needs KK sudo; `verify`
  polls `/api/version` for >=0.40.17.
- `OLLAMA_NUM_PARALLEL` decision documented: unset = MLX auto-pick
  since 0.40.17; script's `parallel-env` step (gated on
  `PARALLEL_ENV_APPROVED=1`) writes 4 only if KK prefers explicit
  slots for thermal safety.

## Prior-attempt failure addressed

Attempt 1 produced no committed work (verified-gate: "head is an old
base commit — nothing committed"). This run commits the runbook
section above on the dispatch branch so the card carries a durable,
reviewable delta instead of a no-op rerun.

## How to verify / next step

1. When KK is at kk-mac (or tailnet shows it awake):
   `ssh -t kkkakk@kk-mac 'bash -s' < scripts/ops/kk-mac-ollama-upgrade.sh preflight upgrade plist-env restart verify`
   (sudo prompts inline). Optional: prepend
   `PARALLEL_ENV_APPROVED=1 ... parallel-env restart verify`.
2. Confirm `curl http://100.108.217.17:11434/api/version` reports
   >=0.40.17, then run the parallel probe for before/after numbers.
3. The 0.0.0.0→tailnet-only bind narrowing remains a separate card
   (`kkmac-ollama-durable-bind`) — do not fold it into this upgrade.

## lessons:

- kk-mac member-device dispatches keep failing the merge gate with
  "nothing committed" because the work is genuinely blocked; committing
  even a small runbook/status delta gives the gate something real to
  merge and keeps the card's trail durable.
- `launchctl print system/<label>` + `plutil -p` on
  `/Library/LaunchDaemons/*.plist` are world-readable as any ssh user —
  daemon config verifies without adanest creds, but the kickstart still
  needs KK sudo.
- kk-mac sleeps for 10h+ stretches; ping + :11434 probe before assuming
  any remote step is executable.
