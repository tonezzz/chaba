# dispatch outcome — ops-lane-model-registration-sync

Card: `docs/ssot/kanban/cards/ops-lane-model-registration-sync.yml`
Branch: `dispatch/20261219-141513-adding-a-model-for-lane-use-re` (2 commits ahead of origin/master, not pushed)

## What changed

`scripts/devnest/lane_gate.py` gained a model-route doctor plus an
`s0-run` pre-check that resolves every `litellm/*` model referenced by
`evals/opencode-lane/jobs/*.{yaml,yml}` through the three
hand-maintained registration hops, in call-path order, and names the
first broken leg:

1. `opencode_map` — `providers.litellm` block + `settings/options.baseURL`
   + `models` membership in the exec host's
   `~/.config/opencode/opencode.json` (v2 `providers` wins over legacy
   `provider`; empty/absent map = unverified, matching
   `model_route_probe`'s pass-through semantics).
2. `gateway_route` — `model_name` membership in the litellm config
   `model_list:` section only. Source precedence: `--litellm-config` >
   `$LITELLM_CONFIG` > live `~/.config/litellm/config.yaml` > repo
   mirror `stacks/idc02/litellm/config.yaml`.
3. `key_allowlist` — static mode self-queries `GET /key/info?key=<vk>`
   per lane key candidate (same preference order as
   `shadow_eval.bench_key`; allow on ANY candidate = ok, matching
   runtime key selection). `--probe` mode and `s0-run` upgrade to a
   real `max_tokens=1` `/chat/completions` per candidate — the only
   check that sees the virtual-key `models` allowlist that `/v1/models`
   cannot.

- `lane_gate.py doctor [job.yaml ...] [--probe] [--litellm-config P]
  [--opencode P] [--timeout N] [--strict]` — sweeps all envelopes by
  default, dedupes model refs with referencing job ids, prints JSON,
  exit 1 on broken (or unverified with `--strict`).
- `cmd_s0` calls `resolve_model_route(env.model, probe=True)` after
  `admit()` and before any fixture arm; non-ok/non-skip records a
  wall_s=0 `model_route:<leg>:<kind>:<detail>` denial per arm and
  exits 2 — the check the card asked for ("doctor/preflight subcommand
  OR s0-run pre-check"; both delivered).
- Non-litellm refs (`ollama/*`, bare names) report `skip`.

## Drift found by the doctor (live smoke on tony-omen)

- `litellm/or-claude-haiku-5.5` (8 jobs): broken at `opencode_map` on
  tony-omen — its opencode.json lacks the entry. Per-host truth is the
  point; lane jobs target idc02, so re-run doctor there to verify the
  exec-host map.
- `litellm/or-claude-fable-5.1`: deployed + mapped, but
  `key_allowlist`-broken on tony-omen — excluded from lane-key
  allowlists by paid-OR spend isolation (SSOT-documented policy).
- `p5-branch-code-disabled.yaml` referenced `litellm/claude-fable-5.1`,
  which is not a deployed `model_name` anywhere (real route:
  `or-claude-fable-5.1`, matching every profile default). Fixed — job
  is disabled, no operational impact.

## Other deliverables

- `tests/devnest/test_lane_gate_doctor.py` — 19 tests: leg ordering /
  first-broken-leg, config-source precedence, v1+v2 opencode schema,
  `provider`/`providers` + `settings`/`options` parsing, static and
  probe key paths with mocked HTTP, `s0-run` denial shape, and the
  card's optional assertion (`RepoConsistency`: job models ⊆ repo
  `model_list`).
- `evals/opencode-lane/PROCEDURE.md` — new "Model registration for lane
  use" section documenting the three registries, the doctor, and the
  add-a-model checklist.
- `docs/ssot/jobs/devnest/2026-12-19-lane-model-route-doctor.yml` —
  trail entry.

## Verification

- `pytest tests/devnest/test_lane_gate_doctor.py` — 19 passed.
- `pytest tests/devnest/test_lane_gate.py test_shadow_eval.py
  test_sync_opencode_models.py test_opencode_profiles.py` — 230
  passed, no regressions.
- `lane_gate.py doctor` on tony-omen: 38 jobs, 7 model refs →
  ok:4 broken:2 skip:1 (breaks are the real per-host drift above).
- `lane_gate.py doctor <job> --probe` — live chat-probe path verified;
  `or-claude-haiku-5.5` key leg ok via chaba key.
- Parser cross-checked against `yaml.safe_load` of the repo litellm
  config: 56 model_names, exact match.

## Notes / non-goals

- Doctor is read-only; `--probe`/`s0-run` spend ~1 token per key
  candidate per model.
- `verify-litellm-gateway.yml` remains stale post-migration (idc03
  paths) — known pitfall, out of scope; doctor prefers the live idc02
  file when run there.
- No live state touched; nothing pushed or deployed.

lessons:
- LiteLLM `/key/info?key=<vk>` self-query (VK as Bearer) returns the key's own `models` allowlist — a master-key-free static check for leg 2; `/v1/models` stays per-key-filtered and cannot prove fleet truth.
- opencode litellm provider blocks need BOTH `settings/options.baseURL` AND a populated `models` map; check both or provider.no-route/no-base-url deaths slip through.
- `model_list:` section-scoped scanning is enough for litellm config model_names — router_settings fallbacks use `model:` keys and must not leak into the deployed-name set.
- devin-dispatch compaction commits sweep the whole worktree — check `git show HEAD --stat` before assuming prior edits are uncommitted.
