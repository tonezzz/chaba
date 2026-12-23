# Dispatch outcome — ansible-ollama-model-catalog (2026-12-04)

## What was built

Closed the ADA-1697 gap: litellm fallback legs assumed models exist on
specific hosts' ollama endpoints with nothing declaring which models live
where. Delivered a declared catalog + idempotent converge + litellm
cross-check, all verified live.

### Audit findings (live /api/tags, 2026-12-04)

| host | bind | live models | litellm legs pointing here |
|---|---|---|---|
| tony-omen 100.75.102.88 | `*` | 19 | `ollama-llama3.2` (llama3.2:3b), `ollama-moondream` (moondream) |
| tony-dell 127.0.0.1:11434 | loopback only | 3 | `ollama-qwen7b`, `chat-local` (qwen2.5:7b-instruct), `ollama-nomic-embed` leg2 (nomic-embed-text) — via idc03 tunnel :11446 |
| kk-mac 100.108.217.17 | 0.0.0.0 tailnet, no ssh | 5 | `ollama-qwen38b-kkmac`, `agent-local`, `summary`, `classify`, `bench` (qwen3:8b) — via admission shim :11447 |
| idc03 100.102.134.91 | tailnet IP only | 4 | `ollama-nomic-embed` leg1 (nomic-embed-text) |
| idc02 100.123.163.11 | tailnet IP only | 2 | none (direct consumers only, SYS-1082) |
| con01 100.72.146.39 | tailnet IP only | 1 | none |
| mn01 | — | no ollama | — |
| colab 127.0.0.1:11434 (idc03 loopback) | ephemeral | gemma3:12b | `colab-gemma3` — excluded from drift by design |

### Files

- `docs/ssot/infrastructure/ssot.ollama-models.yml` — NEW catalog:
  `litellm_endpoints` api_base→host map; per-host `endpoint`,
  `tailnet_ip`, `extras_policy` (strict|report), `models[]` with `role`,
  `keep_alive` intent, `gpu` note, `used_by` leg refs. mn01 declared
  `enabled: false`.
- `ansible/playbooks/ollama-models.yml` +
  `ansible/playbooks/tasks/ollama-models-converge.yml` — NEW converge
  playbook. Per host: GET `/api/tags` diff vs catalog → missing declared
  models pulled via POST `/api/pull` on apply (`ollama_models_apply=true`,
  async 3h for GB pulls); undeclared extras reported, never removed;
  DRIFT-AUDIT verdict per host. idc03 additionally runs the catalog-check
  script and folds dangling litellm legs into its verdict. kk-mac handled
  by a second play with play-level `ansible_connection: local` + tailnet
  API (member device, no ssh).
- `ansible/inventory/hosts.yml` — new `ollama_managed` (idc02, idc03,
  con01, tony-dell, tony-omen) and `ollama_remote` (kk-mac) groups.
- `scripts/ops/ollama-catalog-check.py` — NEW: static check that all 12
  ollama legs in `stacks/idc03/litellm/config.yaml` resolve
  api_base→host→declared model (colab ephemeral skipped); `--live` mode
  diffs `/api/tags` fleet-wide.
- `scripts/ops/converge-check.py` — 6 new CONVERGES pairs. uri pulls are
  command-class → NOT phase-2 auto-appliable; digests stay manual-apply
  (apply cmd printed on the card).
- `docs/ssot/ssot.index.yml` — registered the new SSOT (both sections).
- `docs/ssot/jobs/infrastructure/2026-12-04-ollama-model-catalog.yml` —
  decision/runbook trail.

## Result / verification

- `ollama-catalog-check.py`: **12 ollama legs, 0 dangling, verdict=clean**.
- Playbook `--check` run from tony-dell (canonical controller) against
  all 6 catalog hosts: every host `drift=no`; tony-omen correctly lists
  15 undeclared extras under `report` policy (no false drift card).
- Drift path proven: doctored catalog copy on tony-dell /tmp with a bogus
  declared model → idc02 emitted `drift=yes` with correct detail.
- kk-mac remote play verified end-to-end without ssh.
- `ssot-validate-all`: 11765 files, 0 errors. Committed on dispatch branch
  `dispatch/20261204-140547-...` (473fa573d6f); not pushed.

## How to verify / operate

- Report: `cd ansible && ansible-playbook -i inventory/hosts.yml
  playbooks/ollama-models.yml` (read-only, safe unscoped).
- Apply one host: `... --limit <host> -e ollama_models_apply=true`
  (or `scripts/ansible-run.sh playbooks/ollama-models.yml --limit <host>
  -e ollama_models_apply=true` — the command converge-check cards).
- Leg audit: `python3 scripts/ops/ollama-catalog-check.py [--live]`.
- Next converge-check run picks up the 6 new pairs automatically.

## Notes / follow-ups

- `keep_alive`/`gpu` fields are informational — ollama has no per-model
  keep_alive in the store; enforced nowhere, recorded for audit.
- kk-mac `qwen2.5:32b` stays declared as `experiment` (retired from
  routing 2026-11-30 for GPU heat) — never auto-removed; removal is KK's
  call.
- `ssot.registry.ssot-infrastructure.yml` is ~4000 assets stale
  fleet-wide; new file indexed in `ssot.index.yml` only.

lessons:
- ansible.cfg sets `become = True` globally — any playbook task
  `delegate_to: localhost` must live under a play with `become: false` or
  it dies on interactive sudo.
- ansible `set_fact` evaluates ALL keys before assigning — never
  reference a same-task fact inside another key of the same set_fact.
- Skipped-with-register tasks still define the var (no `.json`) — gate
  post-conditions on `var.json is defined`, not just `var is defined`.
- ollama binds differ per host (loopback-only dell, tailnet-IP idc02/03/
  con01, wildcard omen/kk-mac) — declare a per-host `endpoint`, don't
  assume 127.0.0.1.
- POST /api/pull {"stream": false} is the uniform pull path — several
  ollama hosts have no CLI on PATH, and it also covers ssh-less members.
