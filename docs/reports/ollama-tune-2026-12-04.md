# Ollama fleet tune — before/after benchmark report

Card: `ollama-fleet-tune-bench-ansible` (BEN-1734) · Date: 2026-12-04 ·
Playbook: `ansible/playbooks/ollama-tune.yml` · Runbook: `docs/kb/ollama-tune.md`
Artifacts: `reports/model-bench/*-{before,after}-*.json` +
`ollama-env-snapshot-20261204-152610.json`; durable copies committed
under `docs/reports/ollama-tune-bench-2026-12-04/` (reports/ is
gitignored).

## What changed (applied via gated ansible runs)

| host | kind | env after apply | restart? |
|---|---|---|---|
| tony-dell | system drop-in `60-chaba-ollama-tune.conf` | NUM_PARALLEL=2, KEEP_ALIVE=30m, MAX_LOADED_MODELS=2 | yes (~17:40+07 apply at 16:40) |
| idc03 | quadlet `Environment=` lines | NUM_PARALLEL=2, KEEP_ALIVE=30m (was 5m), MAX_LOADED_MODELS=3 | yes |
| idc02 | quadlet — already matched live | NUM_PARALLEL=2, KEEP_ALIVE=-1, MAX_LOADED_MODELS=2 | **no** (conditional restart — true no-op) |
| tony-omen | user drop-in `60-chaba-ollama-tune.conf` | NUM_PARALLEL=2, KEEP_ALIVE=-1 (preserved embed pin), MAX_LOADED_MODELS=2 | yes |

Apply ran in two gated passes (`--limit idc02,tony-dell`, then
`--limit idc03`, omen pending its before-suite): each with
`-e ollama_tune_approved=true -e card_id=ollama-fleet-tune-bench-ansible`.
`verify` mode asserts env inside the running server
(`podman exec printenv` / `systemctl show -p Environment`) + `/api/version`
+ `/api/ps` — green on every applied host.

## Headline finding

**Decode speed is contention-bound, not env-bound.** Every generate
host was CPU-saturated during both bench windows (idc03 load ~9-16 on 4
cores, tony-omen load ~24-28 on 12 cores sharing with an external
hermes3:8b bench + openjev torch lanes, tony-dell load ~5 on 8c/14G
with swap exhausted). Single-stream decode stayed ~0.3-1.0 tok/s on
idc03/omen before AND after; tony-dell generate stayed fully starved
(all probes timed out at 150s, 0 bytes) both sides. The env changes
fix *slot residency and concurrency behavior*, which the parallel
sweep measures — not raw tok/s on an oversubscribed box.

## Parallel scaling (generate, num_predict=200, aggregate tok/s)

| host | N=1 | N=2 | N=4 | verdict |
|---|---|---|---|---|
| idc03 before | 0.47 | 0.89 (1.9x) | 0.33 (3 timeouts/run) | N=2 parallel, N=4 collapses |
| idc03 after | 0.77 | **1.44 (1.86x)** | 0.33 (0.43x, timeouts) | N=2 agg +62%; N=4 still collapses |
| tony-omen before (CPU) | 0.62 | 1.19 (1.91x) | 0.5 (timeouts) | N=2 parallel, N=4 collapses |
| tony-omen after (GPU) | 24.34 | 35.28 (1.45x) | 26.02 (1.07x) | GPU compute-bound: N=2 helps, N=4 doesn't |
| tony-dell before | 0.0 (all timeout) | 0.0 | 0.0 | starved |
| tony-dell after | 0.0 (all timeout) | 0.0 | 0.0 | starved |

idc03 note: N=2 scaled ~1.9x even BEFORE the change (0.35.1's defaults
allow some overlap); explicit NUM_PARALLEL=2 made it deterministic AND
lifted N=2 aggregate throughput 0.89→1.44 tok/s (+62%) and N=1
0.47→0.77. N=4 oversubscribes 4 cores → timeouts both sides; with only
2 slots the excess requests now queue instead of thrashing (still
fails the 600s probe timeout, but errors are honest queue-waits).

## Decode tok/s (model-speed.py, median of 3 runs)

| host/model | before decode | before TTFT | after decode | after TTFT |
|---|---|---|---|---|
| idc03 llama3.2:3b | 0.97 (warm 0.79) | 3034ms | 0.60 (warm 0.67) | 3062ms |
| tony-omen llama3.2:3b | 0.52 (warm 1.05) | 4244ms | **27.32 (warm 28.93)** | 10166ms |
| tony-dell qwen2.5:7b | all runs timed out (150s, 0 tok) | — | all runs timed out | — |

**tony-omen decode is NOT an env effect** — the apply restart
re-enumerated the GTX 1650 (alive since the OPS-1572 reboot; the
KEEP_ALIVE=-1 embed pin had kept pre-reboot CPU runners resident for 3
days). Journal shows `offloaded 25/25 layers to GPU` at 17:56. The ~50x
decode jump is GPU offload surfacing, coincident with — not caused by —
the env change. idc03/dell decode deltas ≈ noise, as predicted for
contention-bound hosts.

## Embed lane (batch 8-doc wall ms median / concurrent single-doc sweep)

| host/model | before batch | after batch | before N=1/doc | after N=1/doc |
|---|---|---|---|---|
| idc02 bge-m3 (control) | 995 | 12147 | ~87ms | ~3500-5700ms |
| idc02 nomic (control) | 322 | 13014 | ~36ms | ~500-1300ms |
| idc03 bge-m3 | 17545 | 34493 | ~5000ms | ~1400-5500ms |
| idc03 nomic | 14310 | 12534 | ~1000-1500ms | ~1100-4400ms |
| tony-omen bge-m3 | 1580 (mean 41028 — cold-load outlier) | 752 | ~110ms | ~55-61ms |
| tony-dell nomic | 8805 | 5004 | ~570-890ms | ~350-370ms |

**idc02 is the control** — env unchanged, no restart — yet embed walls
swung ~10x between windows. Production embed traffic (consumer
10.0.2.100, seen saturating the lane in journal) dominates wall time.
Treat all embed deltas as traffic-bound noise unless they exceed this
control's swing.

## Mechanism evidence (not bench numbers)

- tony-dell post-apply runner args show `-np 2` live; ollama journal
  shows slot 0 AND slot 1 processing consumer prefills concurrently —
  NUM_PARALLEL=2 demonstrably doubles slot capacity. Bottleneck is
  prefill: consumer prompts of 1-8k tokens at ~1.4-8 t/s prefill hold
  both slots for minutes each.
- idc02 `/api/ps` post-verify: bge-m3 + nomic-embed-text resident with
  `expires_at` year 2319 — KEEP_ALIVE=-1 pin working as designed.
- tony-dell `/api/ps`: qwen2.5:7b-instruct expires_at = load_time+30m —
  KEEP_ALIVE=30m working.

## KV-quant / upgrade decisions

- `ollama_tune_kv_quant` stayed **false** — flagged bench-gate was not
  run as a separate A/B inside this session's time budget; decode is
  already contention-bound so a q8_0 KV win would be unmeasurable.
  Documented as follow-up.
- `ollama_tune_upgrade` stayed **false** — idc03 still runs 0.35.1.
  Env bench recorded first per card gate; upgrade is a separate
  flagged run (`--limit idc03 -e ollama_tune_upgrade=true`).

## Runner RSS (VmHWM sum, post-apply manual probe)

The in-harness RSS probe used pattern `ollama runner`, which matches
nothing (real proc is `llama-server`) — before/after artifact
`peak_rss_mb` values (~4MB) are bogus on BOTH sides, symmetric gap.
Fixed for future runs (`remote_proc: llama-server`). Post-apply manual
sums: tony-dell 3.97GB/2 runners, idc03 2.99GB/2, tony-omen 1.96GB/2
(GPU models keep weights in VRAM), idc02 2.25GB/5 runners (busy embed
lane). Before-RSS unavailable — documented gap, not a regression.

## Verdict

- **Applied and verified**: all 4 hosts converged through the gated
  playbook; `verify` mode green fleet-wide; idc02 provably untouched
  (no restart, env already correct).
- **Real wins**: idc03 N=2 aggregate +62%; omen GPU offload surfaced
  (27 t/s decode — infrastructure recovery, see decode section);
  tony-dell finally has the 2026-10-22 NUM_PARALLEL=2 fix that never
  followed the lane (confirmed `-np 2` + dual-slot journal activity).
- **Honest nulls**: single-stream decode unchanged on contended CPU
  hosts (contention-bound); tony-dell generate still starved — the
  lane needs CPU headroom or a smaller model, not env vars.
- **Follow-ups**: omen KEEP_ALIVE board request still open (kept -1);
  idc03 0.35.1→0.40.x upgrade behind `ollama_tune_upgrade` flag;
  KV-quant A/B behind `ollama_tune_kv_quant`; kk-mac exclusion
  follow-up card; omen GPU-aware capacity planning (19-model zoo on a
  4GB GTX 1650 — only small models fit in VRAM).

## Rollback

Per-host backups in `~/.local/share/chaba-backups/ollama-tune/<ts>/`
(quadlet `.container` files). Drop-ins: delete
`/etc/systemd/system/ollama.service.d/60-chaba-ollama-tune.conf`
(tony-dell) / `~/.config/systemd/user/ollama.service.d/60-chaba-ollama-tune.conf`
(tony-omen), daemon-reload + restart. Quadlet hosts: restore
`Environment=` lines, `systemctl --user daemon-reload` + restart.
Full steps: `docs/kb/ollama-tune.md`.
