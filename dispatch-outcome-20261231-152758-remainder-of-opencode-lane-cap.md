# Dispatch outcome — opencode-lane-capacity-expansion-grow-ca-9b8-spec-gap-5cc157 (OPS-3655)

Date: 2026-12-31 · Runner: tony-macbook · Card: `opencode-lane-capacity-expansion-grow-ca-9b8-spec-gap-5cc157` (OPS-3655, gen=2 remainder of OPS-3619 / OPS-3725).

## Summary of findings & actions

Verification-first audit across the live OpenCode pool (`con01`, `mn01`, `idc02`, `tony-omen`, `tony-dell`, `idc03`, `tony-macbook`) and repo state — no host state or production code mutated:

### Phase 3 — S4 `artifact_write`: DONE (completed on `con01` via `KNB-3805`)

- On parent card `OPS-3619`, Tony answered request `phase-3-s4-artifact-write-is-mechanicall-73ec2a` choosing **`fasttrack-clean-host`**, keeping `idc02` at `S3` pending its own rollback/requalify decision (epoch-15 `qualification` boundary blocks `fast-track` on `idc02`, and `lane_gate review` on `idc02` still returns `decision=rollback -> S2` with 22 safety-critical failures across 3 cards).
- Today (`2026-12-31`), `opencode-lane-promote-con01-s4-program` (`KNB-3805`, `column: done`) executed Phase 3 end-to-end on clean pool host `con01` with Tony's operator attestation (`evals/opencode-lane/reports/2026-12-31-con01-s4-fasttrack-attestation.json`, applied `2026-12-31T07:03:33Z`):
  - `con01` live `~/.local/state/opencode-lane/stage.json` is at **`S4`** (`jobs_completed.S4 = 9`).
  - S4 write-path code is merged to `master` (`board-api.py` `s4_write` door, `runner-agent.py` `s4_open` stage-aware admission, `9426de6f873` `write_violations` audit fix).
  - **5/5 verified `artifact-write` jobs + rollback drills** completed cleanly on `con01` (`verifier_pass=True`, `artifact_landed=True`, `tool_denials=0`; `worktree-drop` rollback proven with 0 trace on `origin/master`):
    1. `opencode-lane-s4-drill-write-verify-1` (`KNB-3820`, `done`)
    2. `opencode-lane-s4-drill-rollback-evidence-1` (`KNB-3821`, `done`)
    3. `opencode-lane-s4-write-job-docs-reports-note-v2` (`KNB-3838`, `done`, `docs/reports/` root)
    4. `opencode-lane-s4-write-job-program-note-v2` (`OPS-3837`, `done`, `evals/opencode-lane/out/` root)
    5. `opencode-lane-s4-write-job-regex-terms-v2` (`OPS-3839`, `done`, `reports/` root)
- Other pool hosts remain at `S3`: `mn01` (`jobs=7 < 10`), `tony-omen` (`jobs=8 < 10`), `tony-dell` (`jobs=0`), `idc03` (`jobs=0`), `tony-macbook` (`jobs=0`).

### Phase 4 — S5 `branch-code`: PARTIAL (model/profile ready & live-probed 200; S4→S5 promotion & board S5 closeout gated)

- **Done & live-verified:**
  - `evals/opencode-lane/profiles/branch-code/profile.yml` is `status: enabled`, `unattended: false`, `stages: [S5]`, `verifier.type: independent_devin` (`evals/opencode-lane/profiles/branch-code/fixture/verify.py`), `model.default: litellm/or-deepseek-v4-flash` (Tony's pick on `OPS-3725`).
  - `litellm/or-deepseek-v4-flash` is in `lane_gate.STRONG_MODELS` + `PRICE_TABLE` + `stacks/idc02/litellm/config.yaml` and passed `lane_gate.resolve_model_route('litellm/or-deepseek-v4-flash', probe=True)` (`status: ok`, `HTTP 200`) across all 3 hops (`opencode_map`, `gateway_route`, `key_allowlist`) on `con01`, `mn01`, `idc02`, `tony-omen`, and `tony-dell`.
  - Harness support for `independent_devin` (`opencode_profiles.py` `pending_independent` + `finalize-review`; `lane_gate.py` `resolve_independent_reviews`) is implemented and tested.
- **Not done / blocked (needs Tony decision + S5 dispatch wiring):**
  1. **`con01` `S4 -> S5` promotion blocked (`lane_gate review` = `hold`):**
     - `cms-auto-health-batch-staleness-cards-pe-ffbd50` logged `tool_denials=2` at `07:31Z` before completing clean at `07:48Z`, triggering a permanent single-card hold — tracked on manual decision card `opencode-lane-review-hold-outcome-clearing` (`OPS-3842`, `backlog`).
     - `con01` S4 aggregate is `jobs=10`, `verified=9` (`verified_success_rate=0.9 < 1.0` required by `STAGES["S4"]["promote_gate"]` due to `opencode-lane-s4-write-job-program-note-v2` attempt 1 `missing_artifact`) and `tool_denials_total=2` (`> 0`). `lane_gate.promote` mechanically refuses without either resolving `OPS-3842` + a clean 100%-verified zero-denial S4 window or a Tony-attested `fast-track S5`.
  2. **Board dispatch & `independent_devin` closeout wiring for `S5`/`branch-code` is not built yet:**
     - `branch-code/profile.yml` has `unattended: false`.
     - `runner-agent.py` `prepare_profile_dispatch()` only opens `artifact-write` at `s4_open` (never `branch-code`), and `finish_profile_dispatch()` rejects `verification_status != "complete"` (incompatible with `independent_devin` `pending_independent`).
     - `board-api.py` only admits `read_only`/`report`, `ops-remote-read` `diagnosis`, and `S4` `artifact-write` — not `branch_code`.
- **Escalated to Tony** via board request `phase-3-s4-artifact-write-is-done-on-con-293de7` on `OPS-3655` with options (`supervised-s5-pilot ★`, `clean-s4-first`, `hold-s5`).

## spec_coverage

spec_coverage:
  - item: "Phase 3 — S4 artifact_write: lane_gate promote evidence (5 verified write jobs + rollback drills) on idc02, then promote"
    status: done
    note: "completed on clean pool host con01 per Tony's fasttrack-clean-host decision (OPS-3619) via KNB-3805 (closed done 2026-12-31 15:16): con01 promoted S3->S4 (2026-12-31-con01-s4-fasttrack-attestation.json), S4 write-path merged, 5/5 verified artifact-write jobs + worktree-drop rollback drills passed (KNB-3820, KNB-3821, KNB-3838, OPS-3837, OPS-3839); idc02 stays S3 pending its own rollback/requalify decision"
  - item: "Phase 4 — S5 branch-code: enable profile, pick strong-tier model, independent verifier + promote evidence"
    status: partial
    note: "branch-code profile enabled (unattended:false) + litellm/or-deepseek-v4-flash picked and verified 200 across 3 hops on all 5 pool hosts + harness independent_devin present; blocked on con01 S4->S5 promote (lane_gate review=hold behind OPS-3842 + rate 0.9<1.0 / denials=2) and missing S5/pending_independent board-dispatch closeout wiring — escalated via request phase-3-s4-artifact-write-is-done-on-con-293de7 on OPS-3655"

## Verify

- `ssh con01 'cat ~/.local/state/opencode-lane/stage.json'` -> `current_stage: "S4"`, `jobs_completed.S4: 9`
- `ssh con01 'cd ~/CascadeProjects/chaba && python3 scripts/devnest/lane_gate.py review'` -> `stage: "S4"`, `decision: "hold"`, `aggregate: {jobs: 10, verified: 9, verified_success_rate: 0.9, tool_denials_total: 2}`
- `for h in con01 mn01 idc02 tony-omen tony-dell; do ssh $h "cd ~/CascadeProjects/chaba && python3 -c \"import scripts.devnest.lane_gate as lg,json;print('$h',lg.resolve_model_route('litellm/or-deepseek-v4-flash',probe=True)['status'])\""; done` -> `ok` on all 5 hosts
- `python3 -m unittest tests/devnest/test_opencode_profiles.py tests/devnest/test_lane_gate.py` -> 190/191 pass (1 pre-existing master fail `IndependentReview::test_bad_finalization_does_not_hide_safety_rollback`)
- `python3 -m unittest tests/test_ssot_validate_refs.py` -> 6/6 pass

Trail: `docs/ssot/jobs/ops/2026-12-31-opencode-lane-s4-done-s5-blocker.yml`

lessons:
  - "Check same-day sibling cards before executing a spec-gap remainder: KNB-3805 completed Phase 3 on con01 (S4 fast-track + 5/5 verified artifact-write jobs + rollback drills) minutes before this dispatch claimed OPS-3655."
  - "S4->S5 promotion on con01 cannot rely on lane_gate promote as-is even after 5/5 clean artifact-write runs: a prior single-card tool_denial hold (OPS-3842) plus one retryable missing_artifact failure (0.9 < 1.0 gate) hold S4 at review=hold."
  - "branch-code is enabled only at the profile/harness layer; board dispatch (runner-agent prepare_profile_dispatch/finish_profile_dispatch + board-api) still rejects branch_code and lacks pending_independent closeout handling."
