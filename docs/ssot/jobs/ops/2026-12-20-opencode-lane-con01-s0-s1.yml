title: con01 opencode lane — S0 qualification → S1 promotion + model enablement

card: opencode-lane-enable-opencode-lanes-1-on-16be2f-spec-gap
date: 2026-12-20
program_parent: KNB-2780 opencode-lane-promote-con01-lane-stage-s-f4f0d3

report: |
  Card: `opencode-lane-enable-opencode-lanes-1-on-16be2f-spec-gap` (remainder of
  `opencode-lane-enable-opencode-lanes-1-on-16be2f` / KNB-2727).
  Program parent: KNB-2780 `opencode-lane-promote-con01-lane-stage-s-f4f0d3`.

  ## What changed (live on con01)

  - **Lane stage S0 → S1.** Ran the full S0 qualification on con01:
    5 shadow_replay fixtures via `lane_gate.py s0-run` (envelopes
    `evals/opencode-lane/jobs/s0-*-con01.yaml`, clones of the idc02 set with
    `target_host: con01`). Result: 4/5 opencode arms verifier-pass
    (mcp-safety landed artifact but failed held-out verify —
    `unverified_exit`), 0 tool denials → `review` decision=promote →
    `promote` applied. `~/.local/state/opencode-lane/stage.json` now
    `current_stage: S1`, `jobs_completed.S0=6`.
  - **litellm chat models re-enabled in `~/.config/opencode/opencode.json`.**
    All chat models carried `disabled: true` — `opencode-models-verify`
    auto-disabled them during the ada-key budget-422 streak (its
    `litellm_creds()` picks `~/.config/opencode-serve.env` first = the
    ada virtual key `sk-5Vu…`, upstream `ada-sec1286` over $30 budget →
    every probe 422s, ok:0/fail:96+). Enabled the same 7-model set idc02
    carries (`or-free-nemotron-{ultra,35,nano}`, `gemini-3.5-flash{,-lite,-free,-lite-free}`,
    `or-deepseek-v4-flash`). Durable: verify state has `auto_disabled: true`
    for all of them, and its re-disable guard (`not rec["auto_disabled"]`)
    skips already-auto-disabled refs — same steady state as idc02.
    `or-claude-haiku-5.5` left disabled (paid OpenRouter route, disabled
    on idc02 too; the 3 s0 clones using it were switched to
    `litellm/gemini-3.5-flash-lite-free`).
  - **Envelope library additions** (`evals/opencode-lane/jobs/`):
    - `s0-{backup-freshness,host-health,mcp-safety,storage-dryrun,worktree-safety}-con01.yaml` — the S0 evidence set.
    - `s1-opsread-con01-20261220.yaml` — the S1 supervised canary, preflight-admit verified (`admit:true` with `OPENCODE_LANES=1` + fresh heartbeat).
    - `s2-pilot-{opsread,opsread-b,ssot,storage,mddb}-con01.yaml` — the 5-job S2 pilot set (verifier `independent_devin`), ready for after S1→S2.

  ## Verification evidence

  - `lane_gate.py stage` → `current_stage: S1` (host-local state).
  - `lane_gate.py review` at S0 → `decision: promote` (4/5 verified, 0 denials).
  - `admit s1-opsread-con01-20261220.yaml` → `admit: true` at lane S1 with
    `OPENCODE_LANES=1`; without the env → `env_gate:OPENCODE_LANES!=1` (correct).
  - `admit s2-pilot-opsread-con01.yaml` at lane S1 → `wrong_stage:job=S2 lane=S1`
    (+ supervised_required, stale_heartbeat) — the transient-deny path works.
  - Live smoke: `opencode run --model litellm/gemini-3.5-flash-lite-free`
    on con01 completes (was `provider.no-route` before the model enable).
  - s0-run records in `~/.local/state/opencode-lane/metrics.jsonl`;
    one infra failure (first attempt, `opencode` not on PATH) excluded by
    `_infra_failure`, plus one provider.no-route record also excluded.

  ## Still blocked (needs Tony / program card)

  - **S1→S2** requires ONE supervised canary with recorded human watch
    (`human_minutes>0`). Envelopes prepared; runbook:
    ```
    cd <chaba checkout on con01>
    OPENCODE_LANES=1 python3 scripts/devnest/lane_gate.py heartbeat s1-opsread-con01-20261220
    OPENCODE_LANES=1 python3 scripts/devnest/opencode_profiles.py run \
      evals/opencode-lane/jobs/s1-opsread-con01-20261220.yaml \
      --supervised --human-observer tony
    ```
    then `lane_gate.py review && lane_gate.py promote`.
  - **S2→S3** requires the 5 prepared s2-pilot jobs each finalized by an
    independent Devin review session (`opencode_profiles.py finalize-review`)
    — ~5 devin sessions of cost, the KNB-2780 open decision
    (organic vs operator-assisted fast-track).
  - Only at S3 can con01 claim unattended staged free_lane envelopes —
    the spec-gap card's consumer proof remains gated there.

  ## Rollback

  - Lane stage: `lane_gate.py demote S0` (or delete
    `~/.local/state/opencode-lane/stage.json` — but that also drops the
    S0 ledger evidence; prefer demote).
  - Model enablement: set `disabled: true` back on the 7 models in
    `~/.config/opencode/opencode.json` (verify job will not fight it —
    it never touches auto_disabled refs).
  - Envelope files: delete the `*-con01.yaml` job files; they are
    additive-only, no consumer references them until run.

  ## Notes / hazards

  - `shadow_eval.run_arm` calls bare `opencode` — PATH must include
    `~/.opencode/bin` on con01 (not on default PATH; runner-agent uses
    `OPENCODE_BIN` but the s0-run path does not).
  - `opencode-models-verify` on con01 (and idc02) probes with the dead
    ada key — `ok:0/fail:96` hourly noise fleet-wide while
    `ada-sec1286` stays over budget. Worth a card if not already covered
    by the litellm key/budget work.
