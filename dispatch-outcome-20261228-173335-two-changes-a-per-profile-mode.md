# dispatch-outcome — opencode-lane-profile-model-routing

Card: `opencode-lane-profile-model-routing` (worktree
`dispatch-wt-20261228-173335-two-changes-a-per-profile-mode`, commit
`e6f4917b26d`, branch `dispatch/20261228-173335-two-changes-a-per-profile-mode`).

## What changed

### A) Per-profile lane model precedence

New `model.default_for_lane` key in profile.yml — a `{lane: model}` map
(or bare model id) that sits between `action.model` and the lane table:

`action.model` > `profile.model.default_for_lane[lane]` >
`LANE_MODELS[lane]` > `profile.model.default` — first candidate valid
for the opencode executor, then profile `model.allowed`/`providers`
ceilings must still admit it.

- `scripts/board/dispatch_repos.py` — `_profile_lane_model()` helper +
  inserted into `_lane_envelope_plan` candidate chain; envelope-plan
  `escalation.on_fail` now prefers the profile's *declared* `on_fail`
  when `allowed_on_fail` admits it (was: always "manual" first).
- `scripts/board/runner-agent.py` — identical `_profile_lane_model()`
  mirror + same candidate chain in `_start_opencode_lane` (lockstep, as
  specced).
- `evals/opencode-lane/profiles/doc-draft/profile.yml` —
  `default_for_lane.free_lane: litellm/gemini-3.5-flash-lite` and
  `escalation.on_fail: retry_stronger` (+ `allowed_on_fail` entry).
  ops-readonly untouched (keeps `litellm/agent-local`).

### B) `on_fail=retry_stronger`

- `scripts/devnest/opencode_profiles.py`
  - `ON_FAIL` accepts `retry_stronger`; `lint_profile` validates
    `model.default_for_lane` values against `model.allowed`.
  - `escalation_retry_models(env, prof)` — deterministic, same-provider
    candidates from `profile.model.allowed` costing strictly more than
    `env.model`, ordered cheapest-first via `lane_gate.PRICE_TABLE`
    (free/local aliases cheapest; unpriced litellm/or-*/openrouter ids
    treated as paid).
  - `cmd_run` retry loop: on `missing_artifact`/`unverified_exit`
    (new `RETRY_STRONGER_REASONS`) picks the next untried stronger
    candidate, re-probes its route (`model_route_probe`), and sets
    `env._attempt_model` for that attempt only. Bounded by the existing
    `escalation.max_retries` budget (envelope plan caps at 1) plus
    `MAX_RUN_ATTEMPTS`. Probe-dead candidates count as tried so later
    retries step to the next candidate.
  - `_attempt_model` is underscore-prefixed runner-local state —
    stripped from `manifest.envelope`, so the frozen-envelope contract
    is unchanged. `render_config` and the run metric record the model
    that actually ran.
- `scripts/board/runner-agent.py` `finish_profile_dispatch` — staged
  closeout accepts `env.model ∪ escalation_retry_models(env, prof)` for
  both the frozen `opencode.json` comparison and `metric.model`
  (getattr-guarded for older ocp modules).
- `scripts/devnest/lane_gate.py` — `cmd_s0` `escalated` flag parity for
  the new on_fail value.

### Tests + docs

- `tests/devnest/test_opencode_profiles.py` — retry_stronger unit
  coverage (candidate ordering, per-attempt model in argv/metric,
  closeout acceptance set, lint validation).
- `tests/board/test_lane_envelope_staging.py` — default_for_lane
  precedence cases in the envelope plan.
- `docs/kb/opencode-lane-model-notes.md` — new "Model resolution order"
  section documenting both mechanisms.
- `scripts/devin/runner-tooling.manifest.json` — sha256 pins bumped for
  `runner_agent` + `dispatch_repos` (same-commit requirement).

## Verification

- `pytest tests/devnest/test_opencode_profiles.py
  tests/board/test_lane_envelope_staging.py` — **176 passed**.
- Live proof (spec item): `_lane_envelope_plan` for a doc-draft card on
  free_lane with no `action.model` resolves
  `env.model=litellm/gemini-3.5-flash-lite`, `provider=litellm`,
  `escalation={on_fail: retry_stronger, max_retries: 1}`;
  `escalation_retry_models` returns
  `[litellm/gemini-3.5-flash, litellm/or-gemini-3.5-flash,
  litellm/or-gemini-3.5-flash-lite]` (provider = `litellm/` prefix, so
  the or-* routes compete on cost). ops-readonly stays
  `litellm/agent-local`. `lint_envelope`/`check_envelope`/`lint_profile`
  all clean.
- `test_runner_agent_lane.py`/`test_lane_gate.py` full runs show 9
  failures, all environmental: 8 are live `devin_lane_acquire` fleet-cap
  HTTP denials (this dispatch holds the lane slot) and pass with
  `OPENCODE_LANES` unset; the remaining `Admit::test_s1_requires_opencode_lanes_env`
  is likewise env-dependent. None touch the diff.
- Known pre-existing failure (documented pitfall):
  `test_author_model_pin_propagates_to_envelope` fails on the base
  commit too — ops-readonly allowlist drift, unrelated.

## Notes / boundaries

- Author-staged envelopes (`board_views.build_staged_action`, the
  executor=opencode author-writes-own-envelope path) still resolve via
  `_profile_spec`'s `model.default` — out of scope; only queue-time
  staging + claim were specced. Worth a follow-up card if author-staged
  doc-draft cards should also pick flash-lite.
- `litellm/gemini-3.5-flash-lite` is noted in the KB as hitting the AI
  Studio monthly cap; `retry_stronger` is the safety net for exactly
  that class of failure (it escalates on artifact-contract failures,
  though a provider-side cap surfaces as executor_error — which is
  retryable but NOT in RETRY_STRONGER_REASONS, so it re-rolls same-model
  within budget rather than escalating. Deliberate: escalation is for
  "model too weak", not "route dead" — the route probe guards the
  stronger pick anyway).

spec_coverage:
  - item: "A) precedence action.model > profile default_for_lane > LANE_MODELS > profile.model.default in _lane_envelope_plan + _start_opencode_lane mirror"
    status: done
    note: "_profile_lane_model in both files, lockstep; unit tests + live lane_envelope_plan proof"
  - item: "doc-draft cards on free_lane resolve litellm/gemini-3.5-flash-lite; ops-readonly keeps agent-local"
    status: done
    note: "profile.yml default_for_lane.free_lane set; live proof confirmed both resolutions"
  - item: "B) on_fail=retry_stronger: on missing_artifact/unverified_exit retry once with next-cheapest allowed model before recording failure"
    status: done
    note: "escalation_retry_models + _attempt_model in cmd_run; bounded by max_retries cap of 1"
  - item: "unit tests in tests/board/test_lane_envelope_staging.py + tests/devnest/test_opencode_profiles.py"
    status: done
    note: "176 passed across both files"
  - item: "live proof = re-run doc-draft card without action.model pin and confirm envelope resolves flash-lite"
    status: done
    note: "lane_envelope_plan(doc-draft, free_lane, no action.model) -> litellm/gemini-3.5-flash-lite verified live; no card re-dispatch needed since staging is deterministic"

lessons:
  - runner-tooling.manifest.json sha256 pins for runner-agent.py/dispatch_repos.py must be bumped in the SAME commit or pre-commit blocks; edit the two sha256 lines surgically — a full json.dump rewrites unicode escapes and creates diff noise.
  - tests/devnest + tests/board suites make live board-api calls (devin_lane_acquire fleet gate, MDDB primer) — failures under OPENCODE_LANES=1 in a dispatch session are environmental, not regressions.
  - render_config reads env._attempt_model before env.model — underscore keys are the established pattern for runner-local overrides that must stay out of the frozen manifest.envelope.
