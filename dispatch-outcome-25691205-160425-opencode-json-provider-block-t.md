# Dispatch outcome — opencode.json provider block + top-level config codified

- card: `opencode-json-provider-block-not-codified` (OPS-1815)
- branch: `dispatch/25691205-160425-opencode-json-provider-block-t` — commits on branch, not pushed
- host: tony-dell (dispatch worktree)

## What was found

- `~/.config/opencode/opencode.json` exists on exactly 3 hosts: tony-dell,
  tony-omen, idc02. idc03/con01/mn01 have none (serve-only / no runner
  lane — `opencode_map_absent` is already a non-breaking note there).
- All 3 carry an identical v2 `providers.litellm` stable block
  (name/env/package/settings.baseURL → idc03 LiteLLM :4000); idc02 adds
  settings.apiKey/timeout extras. `agent.{title,summary,compaction,
  general}` pins are identical on dell+idc02, absent on omen — likely
  lost in the same Dec-2 rebuild as the litellm block.
- `mcp.*`, `skills`, legacy `provider.*` blocks and top-level `model`
  are genuinely per-host (idc02 has 7 MCP servers, dell 1, omen 0) —
  not seedable fleet-wide; left hand-managed by design.
- Card brief was truncated at "Options: (a) ansible template…, (b)
  repo…". Chose (b) repo seed: the file is already written hourly by
  `sync-opencode-models.py` on exactly the hosts that carry it; a
  whole-file ansible template would fight the models-map writer and
  can't express per-host mcp/legacy blocks.

## What changed

| file | change |
|---|---|
| `stacks/services/opencode/opencode.json.seed` | new — canonical baseline: `$schema` + `providers.litellm` stable block (deliberately NO `models` — sync-owned) + `agent.*` pins |
| `scripts/devnest/sync-opencode-models.py` | new `--config-seed PATH`: `merge_fill()` fill-missing deep merge (host values always win, nothing deleted); runs before `provider_map()` so a just-seeded `settings.baseURL` counts as ready; absent file + `--write` creates it (`config_seed_created`); check-mode reports `config_seed_drift`/`config_seed_pending_create`; bad seed = breaking `config_seed_*` |
| `docs/ssot/infrastructure/ssot.jobs.yml` | `--config-seed %h/CascadeProjects/chaba/stacks/services/opencode/opencode.json.seed` added to opencode-models-sync exec on idc02 (*:37), tony_dell (*:41), tony_omen (*:49); notes updated |
| `systemd/generated/{idc02,tony_dell,tony_omen}/opencode-models-sync.service` | re-rendered with new ExecStart |
| `docs/ssot/generated/jobs.*.yml` | catalog re-rendered — also picked up pre-existing drift (hotmail-mail-watch, ada-standby-sync, ada-memory-*, schedule format normalization); generated==source convergence |
| `tests/devnest/test_sync_opencode_models.py` | +6 seed tests (create-on-write, check-mode no-write, never-overwrite, drift report, unreadable seed breaking, v2-over-legacy) |
| `docs/ssot/jobs/devnest/2026-12-05-opencode-config-seed.yml` | job record: decision, fleet state, rollout note, remaining gaps |

## Result / behavior

- The omen Dec-2 loss class now self-heals: next hourly tick after
  install re-creates a wiped file from seed and repairs a stripped
  provider block in place.
- Expected first-tick effect: **tony-omen gains `agent.*` pins**
  (convergence to the dell/idc02 standard — flagged for review);
  idc02/tony-dell report zero drift (verified against a copy of the
  live tony-dell file).
- idc03/con01 unchanged — no runner map by design; adding the flag
  there would provision config they never had.

## How to verify

- `python3 -m pytest tests/devnest/test_sync_opencode_models.py` — 19 passed (448 devnest total).
- `python3 scripts/devnest/sync-opencode-models.py --from-config stacks/idc03/litellm/config.yaml --opencode stacks/idc02/jack-ide/opencode/opencode.json --check` — ok:true (CI gate unchanged).
- `python3 scripts/render-jobs.py --check` — OK 332 jobs, 8 hosts.
- Post-merge rollout: `render-jobs.py --host <h> --ids opencode-models-sync --install` on idc02/tony_dell/tony_omen (dispatch does not install units); first tick shows `config_seed_applied`/`config_seed_created` notes only where drift exists.

## Lessons

- opencode.json has TWO schemas in the wild: legacy `provider.<id>.options.baseURL` and v2 `providers.<id>.settings.baseURL` — `provider_map()` prefers v2; seed/ensure code must handle both.
- The sync job's fill-missing merge is the right codification layer for per-host-divergent config — ansible whole-file templating fights co-writers.
- `docs/ssot/generated/jobs.*.yml` drifts silently — re-render picks up unrelated missing jobs; commit the convergence, it's generated==source.
