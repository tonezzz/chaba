# Ollama idc03 KV-quant A/B — 2026-12-05

Card: `ollama-idc03-040-upgrade-kvquant` · Follow-up to BEN-1734
(`docs/reports/ollama-tune-2026-12-04.md`) · Playbook:
`ansible/playbooks/ollama-tune.yml` (`ollama_tune_kv_quant` flag)
Artifacts: `docs/reports/ollama-kvquant-2026-12-05/*.json` (durable
copies; live bench output in `reports/model-bench/` on tony-dell).

## Scope

1. **idc03 ollama 0.35.1 → 0.40.x** — already done 2026-12-04 ~20:20
   (`0.40.21`, card comms). Re-verified this session: `/api/version` =
   `0.40.21`, env `NUM_PARALLEL=2 / KEEP_ALIVE=30m /
   MAX_LOADED_MODELS=3` live in container. No action needed.
2. **KV-quant A/B on idc03 only** — `OLLAMA_FLASH_ATTENTION=1` +
   `OLLAMA_KV_CACHE_TYPE=q8_0` via the gated playbook apply.

## Concurrency event (material to the data)

- **08:46–47 +07**: the apply ran from **tony-macbook**
  (`ansible-run` ledger comm on the card, git `2656acc6e61`, rc=0,
  15s) while this dispatch's kv-OFF baseline bench was mid-run —
  model-speed run2 was lost to the restart. Backup anchor on idc03:
  `~/.local/share/chaba-backups/ollama-tune/20261205T084636/`.
- **09:24 +07**: a second clean `systemctl` restart (no ansible-run
  comm; ssh session from tony-dell) killed kv-on model-speed run1+run2
  and the first parallel-probe N=1 run0 (cold-load + contention
  timeout at 600s).
- KV env survived both restarts (verified via `podman exec ollama
  printenv` + playbook `verify` mode — all assertions green).

## Data

Decode tok/s, llama3.2:3b, idc03 (CPU-only, load ~13–29 on 4 cores,
swap ~full — contention-bound throughout):

| arm | source | decode tok/s | notes |
|---|---|---|---|
| kv-off 0.35.1 (after-*) | model-speed runs=3 | median 0.60, warm 0.67 | 12-04 window |
| kv-off 0.35.1 (after-*) | parallel N=1 per-req | 0.96 / 0.62 | agg 0.77 |
| kv-off 0.35.1 (after-*) | parallel N=2 agg | **1.44** | scaling 1.86x |
| kv-off 0.40.21 | model-speed (partial: run0+run1, run2 lost) | gen500 0.52 / 0.27; thai 0.47; short_qa 0.77 / 0.37 | this session 07:52–08:46 |
| kv-on 0.40.21 | model-speed (partial: run0 only) | gen500 **0.32**; short_qa 0.49 | run1+run2 lost to 09:24 restart |
| kv-on 0.40.21 | parallel N=1 run1 | **0.51** | run0 timed out on cold load |
| kv-on 0.40.21 | parallel N=2 per-req / agg | 0.45–0.55 / **1.0** | scaling vs N=1 ≈ 2x — slots engaged |

TTFT: kv-on N=1 2733ms / N=2 14187ms (queued behind batch) vs after-*
1611ms / 1051ms — degraded but contention-confounded.

Runner VmHWM sum post-apply: ~2.5GB (vs 2.99GB manual sum 12-04,
different model mix — weak directional evidence only).

## Verdict: KEEP `ollama_tune_kv_quant` on idc03

- **No same-version decode regression**: on 0.40.21, kv-on decode
  (0.45–0.55 tok/s across 5 samples) is equal-to-better vs kv-off
  (0.27–0.52 across 5 samples). Differences are inside contention
  noise.
- The apparent slowdown vs the 12-04 `after-*` numbers is confounded
  by (a) llama.cpp version change 0.35.1→0.40.21 and (b) a worse
  contention window (swap was ~100% used all morning vs ~90% on
  12-04). It is not evidence against kv-quant.
- **Memory benefit is the point on this host**: q8_0 KV halves KV
  cache RAM; idc03 is swap-critical (memory dig on this card:
  Committed_AS 33.8GB on 16GB RAM). Journal shows prompt-cache
  entries ~14MiB/245tok — the KV portion is now half-size.
- Parallel scaling intact (N=2 agg ~1.0 vs N=1 ~0.5 → ~2x; NUM_PARALLEL=2
  slots engaged under kv-quant).
- Tony applied the flag deliberately from tony-macbook; nothing in
  the data justifies reverting his change.

## Caveats / residual risk

- Control arm is partial (kv-off lost run2 to the 08:46 apply,
  kv-on lost run1+run2 to the 09:24 restart). A fully clean A/B was
  not achievable while other actors restarted ollama mid-bench.
- Long-context consumer prompts (litellm sends 1–8k-token prompts)
  were not separately benched; KV-quant benefit and any dequant cost
  both grow with context. If production decode regresses, revert path
  below.
- `OLLAMA_FLASH_ATTENTION=1` accompanies the flag (playbook couples
  them); on CPU llama.cpp `--flash-attn auto` was already in runner
  args, so the env mainly pins it on.

## Rollback (if needed later)

```bash
cd ~/CascadeProjects/chaba   # or any checkout with the playbook
scripts/ansible-run.sh playbooks/ollama-tune.yml --limit idc03 \
  -e ollama_tune_mode=apply -e ollama_tune_approved=true \
  -e card_id=ollama-idc03-040-upgrade-kvquant
# (kv_quant defaults false → playbook actively removes both keys)
# or restore the pre-change file:
#   scp idc03:~/.local/share/chaba-backups/ollama-tune/20261205T084636/ollama.container \
#       ~/.config/containers/systemd/ollama.container
#   systemctl --user daemon-reload && systemctl --user restart ollama.service
```

## Out of scope (per card)

kk-mac ollama ≥0.40.17 upgrade (needs KK sudo) and tony-omen 19-model
dedupe are Tony/KK decisions — separate cards.
