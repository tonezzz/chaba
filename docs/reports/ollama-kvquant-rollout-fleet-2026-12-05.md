# Ollama KV-quant fleet rollout — idc02, tony-dell, tony-omen

Date: 2026-12-05 · Card: `ollama-kvquant-fleet-rollout` (OPS-1781) ·
Playbook: `ansible/playbooks/ollama-tune.yml` (`ollama_tune_kv_quant=true`)
Follow-up to SYS-1749 (idc03 A/B, KEEP — `ollama-kvquant-ab-idc03-2026-12-05.md`).

## Change under test

`OLLAMA_FLASH_ATTENTION=1` + `OLLAMA_KV_CACHE_TYPE=q8_0` applied per host:

- **idc02** — rootless quadlet: two `Environment=` lines added to
  `~/.config/containers/systemd/ollama.container`, user-manager restart.
- **tony-dell** — system unit: two lines appended to managed drop-in
  `/etc/systemd/system/ollama.service.d/60-chaba-ollama-tune.conf`, restart.
- **tony-omen** — user unit: same two lines appended to
  `~/.config/systemd/user/ollama.service.d/60-chaba-ollama-tune.conf`,
  user-manager restart.

kk-mac excluded per card (OPS-1750 — LaunchDaemon + KK sudo).

## Playbook fix found and fixed in this card

The kv-quant **revert path was broken for drop-in hosts** — exactly the
unverified flag SYS-1749 noted. Root cause: `-e ollama_tune_kv_quant=false`
passes the *string* `"false"`, which is truthy in Jinja. The
`ollama_effective_env` combine at `ollama-tune.yml` tested the flag
without `| bool`, so a revert apply would re-render the drop-in **still
containing** the kv keys → silent no-op (file unchanged → no restart).
Quadlet hosts escaped because the remove-task already used `| bool`.

Fix: `combine(ollama_tune_kv_env if (ollama_tune_kv_quant | bool) else {})`.
Verified by `--check --diff` against idc03 (which has the keys live):
revert diff strips exactly the two kv `Environment=` lines and triggers
the conditional restart. Drop-in single-writer audit clean on both hosts
(no other unit/drop-in sets FLASH_ATTENTION/KV_CACHE_TYPE).

## Pre-apply incident found on tony-dell (remediated)

Before baseline, dell's ollama was **wedged**: every `/api/generate` and
`/api/embed` timed out (8-token probe: 0 bytes in 240s; embed: 0 bytes in
60s vs ~5s healthy). Cause: an **18-hour runaway `llama-server`**
(qwen2.5:7b-instruct runner, 138% CPU, `--context-shift` endless
generation) on a host with swap 100% full (16 GB swap, 0 free) and ~2.9 GB
MemAvailable. A governed `unit-lifecycle.yml` restart
(`unit_state=restarted`, card-gated) cleared it: swap recovered to ~7 GB
free, all runners respawned clean, embed wall dropped ~5×.

## Method

- Gen decode: `scripts/bench/model-speed.py` fixed 3-prompt suite
  (short_qa / gen500 / thai), native `/api/generate`, decode tok/s from
  `eval_duration`. `--runs 2` omen, `--runs 1` dell (CPU-bound; one suite
  pass = "one gen run" per card). idc02 is embed-only — `/api/generate`
  400s by design; its signal is the embed probe.
- Embed smoke: `scripts/bench/ollama-parallel-probe.py --embed`
  bge-m3 (idc02, omen) / nomic-embed-text (dell), 8-doc batch ×3.
- No `--max-load` flag exists yet (BEN-1780 not landed); loadavg noted
  per window instead.
- Fleet verify: `ollama-tune.yml -e ollama_tune_mode=verify
  -e ollama_tune_kv_quant=true` → green on all 4 hosts, changed=0.

## Results (decode tok/s)

| host | model | prompt | before | after | delta |
|------|-------|--------|--------|-------|-------|
| tony-omen | llama3.2:3b (GPU) | short_qa | 3.04 cold / 22.14 warm | 42.65 / 39.01 | **+~60%** |
| tony-omen | llama3.2:3b | gen500 | 29.26 / 28.82 | 46.95 / 47.06 | **+~60%** |
| tony-omen | llama3.2:3b | thai | 21.75 / 29.89 | 46.21 / 46.71 | **+~60%** |
| tony-dell | llama3.2:3b (CPU) | short_qa | 9.00 | 8.19 | −9% |
| tony-dell | llama3.2:3b | gen500 | 7.42 | 7.44 | +0.3% |
| tony-dell | llama3.2:3b | thai | 7.48 | 7.65 | +2% |
| tony-dell | — | median | 7.48 | 7.65 | +2% (noise) |
| idc02 | — (embed-only) | — | — | — | n/a |

Embed smoke (8-doc bge-m3 / nomic batch wall, ms; all `ok:true`, 0 errors):

| host | model | before | after | note |
|------|-------|--------|-------|------|
| idc02 | bge-m3 | 19467/11037/11970 | 12490/8593/5175 | improved; N=1 singles 10–18s → 0.3–1.5s |
| tony-dell | nomic | 1518/1008/786 (post-restart) | 1903/649/694 | flat (pre-restart wedged: 4609–5695) |
| tony-omen | bge-m3 | 1622/1309 warm | 1998/1593 warm (quiet re-run) | flat; concurrent-run walls 112s/302s were self-contention with the gen bench |

## Verdict: KEEP on all three hosts

- **tony-omen**: decode *improved* ~60% warm (22–30 → 39–47 tok/s). Plausible
  mechanism: q8_0 KV halves KV memory traffic and FA cuts attention memory —
  the GTX 1650 is bandwidth-bound, so less KV bytes/token reads faster.
  Contention windows differ between runs, but the direction is unambiguous
  and far outside the >20% regression gate.
- **tony-dell**: decode flat within noise (median +2%, worst cell −9% on a
  32-token prompt). CPU dequant cost not visible at this contention level.
- **idc02**: embed-only host — KV cache is not on its request path;
  embed smoke improved post-restart, env verified in-container.
- Correctness: every probe `ok:true`, coherent outputs, Thai leg clean.
- Memory rationale (same as idc03): q8_0 halves KV footprint per slot —
  real headroom on RAM-tight hosts (dell was at swap-100% during the
  pre-apply wedge).

## Caveats

- Omen's decode gain is larger than KV-quant alone should give; part is
  likely a quieter window post-restart. Even discounted, no regression.
- Dell's true pre-kv baseline was unobtainable (wedged lane); baseline
  used the post-restart/pre-kv state — the fairest available control.
- The 18h runaway qwen2.5 generation on dell is worth a follow-up: a
  consumer request with `--context-shift` and no `num_predict` can run
  indefinitely. Not killed here beyond the service restart (which
  cleared it); if it recurs, find the caller (LiteLLM leg / Ada).
- Embed wall-times remain traffic-bound (prior fleet finding); only
  pass/fail + order-of-magnitude used.

## Artifacts

- Bench JSONs: `docs/reports/ollama-kvquant-bench-2026-12-05/` (12 files;
  live copies in gitignored `reports/model-bench/`).
- Playbook fix: `ollama_effective_env` flag coercion (`| bool`) —
  committed on this dispatch branch.
- Backups on hosts: `~/.local/share/chaba-backups/ollama-tune/<ts>/`.
