# Dispatch outcome — ada-jev-url-dead-port-hygiene (SEC-1829)

## What was found

`ADA_JEV_URL` is consumed by **ada-voice** only (no chaba script references
it):

- `backend/realtime_provider.py` `_jev_confirm_probe` — advisory noul probe
  POSTing `{ADA_JEV_URL}/v1/systemone` on confirm-gate decisions (regex
  still enforces; a dead URL only logs "jev advisory probe failed").
- `backend/command_lane.py` `llm_url()` — falls back to `ADA_JEV_URL` when
  `ADA_COMMAND_LLM_URL` is unset.

Dead live references (all now fixed):

| host | file | was | consumers |
|---|---|---|---|
| idc03 | `~/.config/secrets/ada-ha-tony.env` | `http://100.102.134.91:8778` (dead — jev-student moved to omen 2026-11-18) | ada-spend-ledger + ada-scenario-{casting,memory,tools} (oneshot/timer) |
| idc03 | `~/.config/secrets/tony-ha/backend.env` | same dead value | **ada-ha-tony.service (prod voice)** + relays + batch units |
| idc02 | `~/.config/secrets/ada-lab.env` | `http://100.74.146.0:8778` (retired idc01) | ada-lab.service |

Correct target = `http://100.75.102.88:8780` — jev-student-distilmulti on
tony-omen, the "prod gate" confirm student (nest-overview LANES). Verified
live: `/health` 200 and a real `/v1/systemone` noul POST answered. Same value
`ada-chaba.env` already carried — the 11-18 migration missed the other files.

## What changed

- **Live files** via `env-key-set.yml` (surgical, timestamped backups):
  all three files now `ADA_JEV_URL=http://100.75.102.88:8780`.
- **Vault** (`ansible/inventory/host_vars/*/vault.yml`, committed on
  `dispatch/25691205-182648-found-during-jev-stack-relocat`, not pushed):
  - idc03 `ada-ha-tony.env` + `tony-ha/backend.env` JEV → omen:8780
  - idc02 `ada-lab.env` JEV → omen:8780
  - **Also aligned `ADA_COMMAND_LLM_URL` → `http://100.72.146.39:8777`
    (con01) in 6 vault slots** (idc03: ada-chaba/ada-ha-tony/ada-kk-dev/
    kk-ha-backend/tony-ha-backend; tony-omen: ada-kk-dev) — live files were
    already hand-flipped by OPS-1828 but vault still held idc02, and the
    secrets role merges `config | combine(vault)` with **vault winning** —
    the stale vault value would have silently reverted the repoint on the
    next converge.
- **Restarts** via `unit-lifecycle.yml`: `ada-ha-tony.service` (idc03,
    active_sessions was 0) and `ada-lab.service` (idc02). Oneshot/timer
    consumers pick up env per-run — no restart needed; line/tg relays share
    backend.env but have no ADA_JEV_URL code path.
- **SSOT**: `ssot.model-routing.yml` t0 hosts line corrected (jev-student
  is on omen:8780, not idc03:8778); job doc
  `docs/ssot/jobs/security/2026-12-05-ada-jev-url-dead-port-fix.yml`.

## Verification

- Live grep: all three files carry the new value; fleet sweep across
  idc03/idc02/mn01/tony-omen/tony-dell/con01 finds **zero** remaining refs
  to `100.102.134.91:8778` or `100.74.146.0:8778` in live secrets
  (.bak/_attic snapshots excluded — inert).
- `/proc/<pid>/environ` of both restarted services shows the new value —
  consumer proof, not just file proof.
- `ada-ha-tony.service` + `ada-lab.service`: active/running, NRestarts=0,
  `/api/health` ok=true post-restart.

## Follow-ups carded

- **SEC-1841** — `env-key-set.yml` `restart_units` is dead code:
  `env_line_result` is registered on both Set and (always-skipped) Unset
  tasks, so the restart gate never sees `changed=true`.
- **SEC-1842** — `secrets-converge` apply is not currently a clean no-op:
  GEMINI_API_KEY drift (idc03 gemini-api-key.env, idc02 chaba-paid.env),
  undeclared live keys on idc02 litellm-keys.env would be dropped,
  idc03 ktb.txt declared-but-missing. Until reconciled, env-key-set is the
  safe surgical path.

## How to verify

```
ssh idc03 'grep ADA_JEV_URL ~/.config/secrets/ada-ha-tony.env \
  ~/.config/secrets/tony-ha/backend.env'   # both -> http://100.75.102.88:8780
ssh idc02 'grep ADA_JEV_URL ~/.config/secrets/ada-lab.env'
curl -s http://100.75.102.88:8780/health   # jev-student prod gate
```

Commit `0a70377b2c7` on the dispatch branch (vault re-encrypts whole files,
so the diff is large but only the listed keys changed — verified by
decrypt+parse, values not printed).

lessons:
- secrets role merge order is `config | combine(vault)` — VAULT WINS on
  collision; hand-flipping a live env file without updating vault.yml gets
  silently reverted by the next converge (OPS-1828 hit this on
  ADA_COMMAND_LLM_URL; aligned here).
- env-key-set.yml restart_units never fires (env_line_result double-registered
  by the skipped unset task) — restart consumers via unit-lifecycle.yml.
- Card scoped one file; the same dead value lived in tony-ha/backend.env —
  the file the PROD service actually loads. Grep the whole secrets dir
  recursively incl. subdir slots (tony-ha/, kk-ha/, …) before declaring a
  secrets fix done.
- ADA_JEV_URL feeds two ada-voice paths (confirm-gate advisory probe +
  command_lane fallback); a dead value degrades silently — it is not just
  bench config.
- Before running secrets-converge apply, diff live-vs-render per slot —
  whole-file converge drops undeclared live keys and reverts drifted ones
  (found litellm/gemini/ktb drift; carded SEC-1842).
