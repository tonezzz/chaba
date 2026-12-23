# Dispatch outcome — ollama-kvquant-fleet-rollout (OPS-1781)

Date: 2026-12-05 · Branch: `dispatch/25691205-094939-context-sys-1749-a-b-on-idc03-` · Commit: `b2ebdb520f6`

## What changed

**Playbook fix (the card's step 1 catch):** `ansible/playbooks/ollama-tune.yml`
`ollama_effective_env` tested `ollama_tune_kv_quant` without `| bool`. Since
`-e` extra-vars arrive as strings, `-e ollama_tune_kv_quant=false` is
Jinja-truthy → a revert apply would re-render the managed drop-ins
(tony-dell system, tony-omen user) **still containing** the kv keys —
silent no-op, no restart. Quadlet hosts escaped via the remove-task's own
`| bool`. Fixed to `(ollama_tune_kv_quant | bool)`; verified by
`--check --diff` against idc03 (which has the keys live): revert strips
exactly `OLLAMA_FLASH_ATTENTION` + `OLLAMA_KV_CACHE_TYPE` and fires the
conditional restart. Drop-in single-writer audit clean on both hosts.

**Applied + verified + benched on all 3 hosts — verdict KEEP x3:**

| host | decode before→after | embed | verdict |
|---|---|---|---|
| tony-omen (GPU, llama3.2:3b) | warm median 28.82→46.71 tok/s (+62%) | bge-m3 pass, flat warm | KEEP |
| tony-dell (CPU, llama3.2:3b) | median 7.48→7.65 (+2%, noise) | nomic pass | KEEP |
| idc02 (embed-only) | n/a | bge-m3 improved | KEEP |

Env verified per mechanism: `podman exec printenv` (idc02),
`systemctl [--user] show -p Environment` + drop-in file + `/proc` environ
(omen), `systemctl show` + drop-in (dell). Playbook `verify` mode green
fleet-wide, changed=0.

**Pre-apply incident on tony-dell:** ollama was wedged — an ~18h runaway
qwen2.5:7b llama-server (`--context-shift`, no num_predict, 138% CPU) on a
swap-100% host; every generate AND embed timed out. Cleared via governed
`unit-lifecycle.yml` restart (card-gated) before baseline — swap recovered
~7GB free, embed ~5× faster. Follow-up noted on card: cap num_predict or
find the runaway caller.

## Artifacts

- `docs/reports/ollama-kvquant-rollout-fleet-2026-12-05.md` — full report
- `docs/reports/ollama-kvquant-bench-2026-12-05/` — 12 durable bench JSONs
- `docs/ssot/jobs/infrastructure/2026-12-05-ollama-kvquant-fleet-rollout.yml`
- `docs/kb/ollama-tune.md` — revert-verified note + `| bool` lesson
- Card comment posted with comparison table; final comms entry added.

## How to verify

- `scripts/ansible-run.sh playbooks/ollama-tune.yml -e ollama_tune_mode=verify -e ollama_tune_kv_quant=true` → green, changed=0.
- `git show b2ebdb520f6` — playbook fix + report + bench JSONs + jobs SSOT.
- Live env: `ssh idc02 'podman exec ollama printenv | grep OLLAMA'`;
  `ssh tony-dell 'systemctl show ollama -p Environment --value'`;
  `ssh tony-omen 'systemctl --user show ollama -p Environment --value'`.

lessons:
- Ansible `-e key=false` passes the STRING "false" (Jinja-truthy) — every
  boolean gate on an extra-var must use `| bool`; a bare `if var` silently
  inverts intent on the false path. Bit ollama-tune's drop-in revert.
- `--check --diff` against a host that ALREADY has the target state live
  (idc03 had kv keys) is the cheapest real proof of a remove/revert path —
  no mutation needed.
- A `--context-shift` llama-server generation with no num_predict can run
  for 18h+ at 138% CPU and wedge a whole ollama lane under swap pressure —
  tony-dell needed a governed restart before it could bench at all.
- Embed probes run concurrently with gen benches self-contaminate on
  single-GPU/loaded hosts — run the quiet re-probe after, or sequence them.
- model-speed.py has no `--max-load` yet (BEN-1780 unlanded); record
  loadavg in card comments as the substitute.
