# docs/kb/kkmac-ollama-lane.md

## kk-mac Ollama Lane Documentation

### Overview
The kk-mac host runs Ollama services under the `adanest` account. Since
2026-11-19 `net.adanest.ollama.plist` binds `0.0.0.0` — reachable directly
on the tailnet at `100.108.217.17:11434` (and on LAN `192.168.0.101:11434`
+ `192.168.2.90:11434` — verified answering 2026-11-24 — until the bind is
narrowed to the tailnet IP; needs KK sudo on kk-mac, card
`kkmac-ollama-durable-bind`). `OLLAMA_HOST=0.0.0.0:11434` is confirmed in
`/Library/LaunchDaemons/net.adanest.ollama.plist` EnvironmentVariables
(verified 2026-11-24 via `launchctl print system/net.adanest.ollama` —
system domain is readable as kkkakk, no adanest access needed), so the
bind survives reboot. The fleet path on idc03 is
`kkmac-admission-shim.service` (`127.0.0.1:11447`), an Ada Nest admission
gate that proxies to the tailnet bind. The older ssh tunnel
`kkmac-ollama-tunnel.service` (`127.0.0.1:11445 -> kk-mac:11434`) is
installed but **disabled** — kept only as a loopback-bind rollback; it
flapped ~19k restarts while enabled. The LiteLLM routes for these models are:

- `ollama-qwen32b-kkmac`
- `ollama-qwen38b-kkmac`
- `ollama-qwen25vl7b-kkmac`
- `ollama-llama32-3b-kkmac`

---

### Setup & Capabilities
From `docs/ssot/infrastructure/ssot.audit.hosts.yml`:
- **Account**: `adanest` (non-root)
- **Network**: `0.0.0.0` bind since 2026-11-19 — tailnet
  `100.108.217.17:11434` + LAN `192.168.0.101:11434` +
  `192.168.2.90:11434` (narrow-to-tailnet pending KK sudo —
  `OLLAMA_HOST` durability VERIFIED 2026-11-24 in the LaunchDaemon
  plist)
- **Admission gate**: `kkmac-admission-shim.service` on idc03 (`127.0.0.1:11447`)
  proxies to `http://100.108.217.17:11434` (added 2026-11-14, card
  kk-mac-gateway-admission-shim; upstream repointed off the tunnel
  2026-11-19). LiteLLM kk-mac api_base entries point at
  :11447, not :11445 — the shim returns 503 instantly when the Ada Nest
  heartbeat is stale (>900s), `cpu_temp_c`>60, disk<20G, or the node is
  busy, so the router fails fast to the paid leg. `GET :11447/health`
  shows the live snapshot; drain switch is
  `touch $XDG_RUNTIME_DIR/kkmac-admission-shim.deny`.
- **Tunnel (fallback, disabled)**: `kkmac-ollama-tunnel.service` on
  idc03 — `ssh -N -L 127.0.0.1:11445:127.0.0.1:11434 kkkakk@kk-mac`,
  `Restart=always`. Disabled 2026-11-17 after ~19k restart flaps while
  kk-mac slept; unit file now declared in `stacks/idc03/litellm/`
  (deploy.sh installs it, never enables). Re-enable only for a
  loopback-bind rollback: repoint shim `KK_SHIM_UPSTREAM` to
  `http://127.0.0.1:11445`, enable the tunnel, restart the shim.

---

### Ollama >=0.40.17 upgrade (card `kkmac-ollama-04017-upgrade`, OPS-1750)

kk-mac runs ollama 0.40.8 via the `net.adanest.ollama` LaunchDaemon
(Homebrew-managed at `/opt/homebrew/bin/ollama`, runs as `adanest`,
bind `0.0.0.0:11434`). >=0.40.17 makes the MLX engine auto-pick
1/2/4/8 parallel slots from free memory; <0.40.17 MLX serializes
requests regardless of `OLLAMA_NUM_PARALLEL` (upstream
ollama/ollama#17280; PR #17317 still open for full continuous
batching).

**Status: BLOCKED on KK** — the daemon lives in the system domain and
only KK's sudo can kickstart it. kk-mac is a member device that sleeps
without warning; re-check tailnet reachability
(`ping 100.108.217.17`, `curl http://100.108.217.17:11434/api/version`)
before scheduling. SSH key seeding for `kkkakk@kk-mac` is also pending
KK sign-off.

Recheck log: 2026-12-05 08:30 offline (attempt 1), 13:10 offline
(attempt 2), 16:50 offline — tailscale "last seen 19h ago", ping 100%
loss, :11434 silent (attempt 3, mn01). No remote path exists until KK
signs off SSH seeding AND the Mac is awake.

When KK is at the machine (all prep is committed — nothing to write):

```bash
# on kk-mac as kkkakk (or: ssh -t kkkakk@kk-mac 'bash -s' < scripts/ops/kk-mac-ollama-upgrade.sh ...)
bash scripts/ops/kk-mac-ollama-upgrade.sh preflight upgrade plist-env restart verify
# optional, only if KK wants explicit slots instead of MLX auto-pick:
PARALLEL_ENV_APPROVED=1 bash scripts/ops/kk-mac-ollama-upgrade.sh parallel-env restart verify
```

The script gates on `hw.model=Mac16,9`, is idempotent (brew no-op if
current), backs up the plist before any env rewrite, and `verify`
polls `/api/version` until it reports >=0.40.17. `OLLAMA_NUM_PARALLEL`
unset = MLX auto-pick since 0.40.17 — only set it (the script defaults
to 4) if single-slot thermal safety is preferred; that is KK's call.

Bench before/after with
`scripts/bench/ollama-parallel-probe.py --base-url http://100.108.217.17:11434`;
`qwen3:8b` is the lane default (~60 tok/s warm). Keep the `0.0.0.0`
bind question separate — that is card `kkmac-ollama-durable-bind`.

---

### Model Registration Requirements
Per `docs/kb/opencode-lane-model-notes.md` and `docs/ssot/infrastructure/ssot.audit.hosts.yml`:
1. **Register in idc02's opencode provider map**
2. **Add to a profile's `model.allowed` list**
3. **Verify model compatibility with LiteLLM routes**

---

### Operational Notes
- **Fleet tune exclusion**: kk-mac is deliberately NOT in the
  `ollama_hosts` ansible group (`ansible/playbooks/ollama-tune.yml`,
  card ollama-fleet-tune-bench-ansible) — env changes need KK sudo for
  the LaunchDaemon, and <0.40.17 MLX serializes anyway. Tracked as a
  follow-up; runbook for the managed hosts: `docs/kb/ollama-tune.md`.
- **Tunnel Resilience**: N/A while the direct tailnet bind is primary —
  the disabled tunnel flapped ~19k restarts against a sleeping member
  device. If re-enabled for rollback, expect the same flap pattern.
- **Security**: ollama binds `0.0.0.0` — tailnet AND both home-LAN
  subnets reachable (verified 2026-11-24). Narrow `OLLAMA_HOST` to
  `100.108.217.17` in `/Library/LaunchDaemons/net.adanest.ollama.plist`
  with KK's sudo when available (SEC-0985 tailnet-only intent); note a
  single-address bind drops loopback too — the ssh-tunnel fallback then
  needs its `-L` target changed to the tailnet IP (comment in the unit
  file covers this).
- **Model Usage**: Ensure models are registered in both the provider map and allowed lists before invocation.
- **Model sizing (benched 2026-11-20, `docs/reports/kk-mac-llm-bench-2026-11-20.md`)**:
  `qwen3:8b` is the lane default (~60 tok/s warm, 2/2 verified). 20B+
  footprints are not lane-safe under owner workloads — `gpt-oss:20b`
  (~14 GB) breached the 50% memory-abort floor at load; `qwen3:30b-a3b`
  (18.6 GB, fast at 92 tok/s but thinks aloud despite `think:false`)
  drove free memory to 20% on a second call. The MEM-1043 guard
  (60% pre-load / 50% abort) failed closed on every breach.
- **Quiet-hours gate (added 2026-11-20)**: the lane worker's `gate()`
  honors `DEVNEST_KK_MAC_QUIET_HOURS="HH:MM-HH:MM"` (kk-mac local time,
  wraps midnight; a malformed value fails closed). Opt-in — set it in
  the installed `net.adanest.kk-llm-worker` plist during an
  owner-approved window; suggested `23:00-07:00`.
- **One-shot rollback**: `touch ~/.cache/kk-llm-worker.drain` on kk-mac
  drains instantly; `launchctl bootout gui/$(id
  -u)/net.adanest.kk-llm-worker` + removing the plist unpersists the
  worker. Fleet side: `touch $XDG_RUNTIME_DIR/kkmac-admission-shim.deny`
  (shim 503s → paid leg). All decline paths fail closed
  to the next lane — rollback never strands a card.
- **Loopback-bind rollback** (only if the tailnet bind is lost):
  `systemctl --user enable --now kkmac-ollama-tunnel.service` on idc03,
  set shim `KK_SHIM_UPSTREAM=http://127.0.0.1:11445`, restart the shim.
