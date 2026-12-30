# Ollama fleet tuning — env convergence + benchmark harness

Card: `ollama-fleet-tune-bench-ansible` (BEN-1734). Built 2026-12-04.

The fleet's `OLLAMA_*` env is converged by
`ansible/playbooks/ollama-tune.yml` (inventory group `ollama_hosts`).
Do **not** hand-edit env on the hosts — the playbook is the single
writer for the tune keys; drift shows up as `--check --diff` changes.

## Fleet map

| host | unit kind | bind | version (2026-12-04) | role |
|------|-----------|------|----------------------|------|
| tony-dell | system `ollama.service` (`User=ollama`) | `127.0.0.1:11434` loopback | 0.40.8 | chat-local lane: qwen2.5:7b-instruct + nomic-embed |
| idc03 | rootless quadlet `~/.config/containers/systemd/ollama.container` (`Network=host`) | `127.0.0.1:11454` loopback | 0.40.21 (live-verified 2026-12-30) | embedding-only local fallback: bge-m3 + nomic; generative serving retired (OPS-3744), `:11434` reserved for the Colab reverse tunnel |
| idc02 | rootless quadlet | `100.123.163.11:11434` | 0.40.4 | embed-only: bge-m3 + nomic-embed-text |
| tony-omen | user `~/.config/systemd/user/ollama.service` | `0.0.0.0:11434` | 0.40.3 | 8-model keep-set after 2026-12-05 zoo dedupe (was 19/~60GB — see ssot.ollama-models.yml); GTX 1650 GPU live since OPS-1572 reboot (runners offload to CUDA0 after 2026-12-04 restart — KEEP_ALIVE=-1 had pinned pre-reboot CPU runners); bge-m3 embed primary + litellm llama3.2:3b/moondream legs + voice-miniapp hermes3:8b |
| kk-mac | LaunchDaemon (KK sudo) | tailnet `100.108.217.17:11434` | 0.40.8 | **excluded** — member device; <0.40.17 MLX serializes (follow-up card) |

Unit-kind → managed surface:

- **quadlet** (idc02/idc03): `Environment=` lines inside `[Container]`
  of `ollama.container`, converged via `lineinfile`. Verify with
  `podman exec ollama printenv <VAR>` — `systemctl show -p Environment`
  does NOT show container env (it lives in the generated unit's
  `podman run --env` args).
- **system** (tony-dell): drop-in
  `/etc/systemd/system/ollama.service.d/60-chaba-ollama-tune.conf`
  (become/root).
- **user** (tony-omen): drop-in
  `~/.config/systemd/user/ollama.service.d/60-chaba-ollama-tune.conf`.
  Existing drop-ins `10-keepalive.conf` (KEEP_ALIVE=-1 embed pin),
  `20-warm.conf` (bge-m3 preload), `models-path.conf` are untouched.

## Env vars

| var | meaning | notes |
|-----|---------|-------|
| `OLLAMA_NUM_PARALLEL` | parallel decode slots per loaded model | memory ≈ num_ctx × slots; 2 lets short calls interleave with long syntheses (2026-10-22 head-of-line fix) |
| `OLLAMA_MAX_LOADED_MODELS` | cap on concurrently resident models | default 3 (CPU); 2 keeps RSS bounded on small hosts |
| `OLLAMA_KEEP_ALIVE` | unload delay; `-1` = pin forever | `-1` is load-bearing on embed lanes: cold bge-m3 load (~14s+) races the embed pool's 8s timeout |
| `OLLAMA_FLASH_ATTENTION` | FA kernel | required for KV quant; bench-gated (`ollama_tune_kv_quant`) |
| `OLLAMA_KV_CACHE_TYPE` | `q8_0` halves KV RAM | llama.cpp engine only — NOT MLX; CPU dequant can regress decode |
| `OLLAMA_MAX_QUEUE` | request queue depth | left at default 512 |
| `OLLAMA_HOST` | bind address | managed only where port separation is load-bearing — idc03 is pinned to `127.0.0.1:11454` (OPS-3744) |

`num_thread` has **no** env var — per-request `options.num_thread` or
Modelfile only.

## Desired env (the decision record — lives in the playbook vars)

| host | NUM_PARALLEL | KEEP_ALIVE | MAX_LOADED_MODELS |
|------|--------------|------------|-------------------|
| tony-dell | 2 | 30m | 2 |
| idc03 | 2 | 30m | 3 |
| idc02 | 2 | -1 | 2 |
| tony-omen | 2 | 15m | 2 |

Current deviation notes: tony-omen KEEP_ALIVE is `15m` since the
2026-12-08 VRAM-budget decision; the bge-m3 embed pin is request-level
via `ollama-warm-bge.timer`, not env `-1`. idc02 keeps `-1` per its
live MEM-1576 rationale (embed-only host). idc03 additionally carries
`OLLAMA_HOST=127.0.0.1:11454` — permanent local embedding must never
squat on the Colab reverse-tunnel port `:11434`.

## Runbook

```bash
cd ansible
# 1. preview (always first)
ansible-playbook playbooks/ollama-tune.yml --check --diff
# 2. baseline env snapshot (read-only, writes reports/model-bench/)
ansible-playbook playbooks/ollama-tune.yml -e ollama_tune_mode=snapshot
# 3. benches — see "Benchmarking" below (run BEFORE apply)
# 4. apply one host first, verify, then the rest
ansible-playbook playbooks/ollama-tune.yml --limit idc03 \
  -e ollama_tune_mode=apply -e ollama_tune_approved=true \
  -e card_id=ollama-fleet-tune-bench-ansible
# apply runs the verify asserts itself at the tail (post-restart env
# proof, skipped under --check). ollama_tune_mode=verify stays for
# ad-hoc re-checks without mutating:
ansible-playbook playbooks/ollama-tune.yml --limit idc03 \
  -e ollama_tune_mode=verify
# 5. repeat benches, write the before/after report
```

Restart cost: `systemctl restart ollama` = seconds of lane
unavailability; every consumer has a fallback (chat-local →
llama3.2:3b@omen via the admission shim, embed LB → other leg,
mcp-llama → omen Ollama/LiteLLM chain).

KV-quant (bench-gated, off by default): add
`-e ollama_tune_kv_quant=true` to apply. When the flag is off the two
keys are actively removed from quadlet files and dropped from the
drop-in render — convergence works both ways (revert verified
2026-12-05, OPS-1781: `-e` passes strings, so every flag test in the
playbook must use `| bool`; a bare truthiness check silently kept the
kv keys in drop-in reverts). Fleet verdict KEEP on idc02/tony-dell/
tony-omen — see docs/reports/ollama-kvquant-rollout-fleet-2026-12-05.md.
Suggested gate: bench on ONE host (`--limit idc03`) first; only
fleet-apply if decode tok/s does not regress.

idc03 image upgrade (0.35.1 → 0.40.x): `-e ollama_tune_upgrade=true`
with `--limit idc03`, AFTER the env bench is recorded. Pre-pull image
id is captured in the run for rollback
(`podman tag <old-id> docker.io/ollama/ollama:latest` + restart restores).

## Benchmarking

All artifacts land in `reports/model-bench/` (repo-relative).

```bash
# single-stream suite (TTFT, decode tok/s, RSS) — generative cells are
# tony-dell qwen2.5:7b-instruct (via ssh) and tony-omen llama3.2:3b.
# idc02 and idc03 are embed-only — /api/generate is intentionally absent
# from their benchmark target set.
python3 scripts/bench/model-speed.py \
  --targets scripts/bench/targets.ollama-tune.yml --runs 3 \
  --label before        # then --label after

# Every result JSON now carries server-side observability:
#   summary.contention      — server-host loadavg(1/5/15) + MemAvailable
#                             + swap-used sampled at run start
#   runs[].server_mem_mb    — peak cgroup memory.current during that leg
#   result.server_mem       — cgroup path + peak/last/swap/high-water
# Gate contended boxes: --max-load N refuses (exit 3) when the
# server-host 1-min loadavg exceeds N; --allow-contended runs anyway
# and stamps every run "contention_exceeded": true. Per-target yaml
# keys mem_unit / mem_cgroup / mem_ssh override the auto-resolution
# (systemctl [--user] show <unit> -p ControlGroup; host =
# mem_ssh > rss_ssh > ssh > host_tag for remote base_urls).

# concurrency sweep N=1,2,4 + TTFT, per host/model. Do NOT run
# generative probes against idc03 — it is embedding-only (OPS-3744).
# Its loopback embed fallback can be measured over ssh:
python3 scripts/bench/ollama-parallel-probe.py \
  --ssh idc03 --base-url http://127.0.0.1:11454 --embed \
  --model bge-m3:latest --host-tag idc03 \
  --embed-sweep 1,2 --runs 2 --label before
# tony-dell is loopback-only — pipe via ssh:
python3 scripts/bench/ollama-parallel-probe.py \
  --ssh tony-dell --base-url http://127.0.0.1:11434 \
  --model qwen2.5:7b-instruct --host-tag tony-dell \
  --parallel 1,2,4 --runs 2 --label before

# embed batch + concurrent embed sweep (the NUM_PARALLEL surface for
# embed-only lanes):
python3 scripts/bench/ollama-parallel-probe.py \
  --base-url http://100.123.163.11:11434 --embed \
  --model bge-m3:latest --host-tag idc02 \
  --embed-sweep 1,2,4 --runs 3 --label before
```

Verdict logic: aggregate decode tok/s at N=2 vs N=1 — ≥1.5× = parallel
slots engaged, ~1× = serialized behind one runner. Embed sweep compares
batch wall_ms at each concurrency level.

## Rollback

1. `ansible-playbook playbooks/ollama-tune.yml --check --diff` shows the
   diff; apply-mode backups of every touched file are under
   `~/.local/share/chaba-backups/ollama-tune/<ts>/` on each host.
2. Quadlet hosts: restore `ollama.container` from the backup (or delete
   the five managed `Environment=` lines), then
   `systemctl --user daemon-reload && systemctl --user restart ollama.service`.
3. tony-dell: `rm /etc/systemd/system/ollama.service.d/60-chaba-ollama-tune.conf`
   then `systemctl daemon-reload && systemctl restart ollama.service`.
4. tony-omen: `rm ~/.config/systemd/user/ollama.service.d/60-chaba-ollama-tune.conf`
   then `systemctl --user daemon-reload && systemctl --user restart ollama.service`
   (10-keepalive.conf still pins KEEP_ALIVE=-1 — unchanged either way).
5. idc03 image rollback (only if `ollama_tune_upgrade` ran):
   `podman tag <pre-pull image id> docker.io/ollama/ollama:latest` +
   `systemctl --user restart ollama.service`; the id is in the apply log.
