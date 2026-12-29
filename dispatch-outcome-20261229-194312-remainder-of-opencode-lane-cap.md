# dispatch outcome — opencode-lane-capacity-expansion spec-gap remainder (OPS-3530 Phases 3/4/5), attempt 2

Attempt 2 (con01, 2026-12-29 ~19:43+07). Prior two attempts on this card
failed fast on tony-omen (exit=1, no work). This attempt found real
work: Phase 5 sibling-leg restore executed end-to-end, Phase 4
profile enablement landed in repo, and Phase 3 turned out to be
mechanically blocked in a NEW way — escalated to Tony.

## What this attempt did

### Phase 5 — flash-free leg restore: DONE, deployed, verified

- Probed all GEMINI_FREE_KEYS_01..10 on idc02 directly against
  `gemini-3.5-flash:generateContent` (~13:05-13:20Z, well past the
  ~07:00Z daily reset): **every restored key (_01.._04, _09, _10)
  returned HTTP 200** — earlier same-day probes showed 503
  high-demand / one curl timeout; upstream capacity flake cleared.
- Repo: `stacks/idc02/litellm/config.yaml` — re-added the 6 zero-price
  legs to `gemini-3.5-flash-free` (group is again all 10 keys,
  matching flash-lite-free and gemini-3.1-pro-free); comment records
  the restore + the _06 finding.
- Deployed per precedent: backup
  `~/.config/litellm/config.yaml.bak-20261229-restore6` on idc02, scp
  repo->live (md5 f6f4680fb9949018e951dba75973d02f == repo),
  `systemctl --user restart litellm.service`.
- Verified: `/v1/chat/completions` on `gemini-3.5-flash-free` -> 200,
  `gemini-3.5-flash-lite-free` -> 200 via LITELLM_KEY at
  http://100.123.163.11:4000 (litellm binds tailnet IP only —
  127.0.0.1:4000 refuses; cost me one probe cycle).
- NEW finding: `GEMINI_FREE_KEYS_06` returns **401 "API key not
  valid"** on flash AND flash-lite — dead key (was michael-paid
  project free tier). Legs stay wired (cooldown parks it); flagged
  for Tony to re-mint/rotate.

### Phase 3 — S4 artifact_write: BLOCKED, escalated (new mechanical finding)

- Verified prerequisites: OPS-3545 fix a240b8aa IS in origin/master;
  idc02 stage.json still S3.
- **fast-track is mechanically refused on idc02**: stage.json carries
  an ACTIVE `qualification` boundary (epoch-15 requalify,
  2026-12-19T04:14Z) and `lane_gate.fast_track()` hard-refuses when
  `st["qualification"]` is set — no code path ever clears it. The
  approved "fix-then-fasttrack" door does not exist on this host.
- `lane_gate review` on idc02 right now: **decision=rollback -> S2**
  ("22 safety-critical failure(s) across 3 card(s): mutating_command,
  tool_denial, verifier_peek" in the post-boundary S3 window;
  verified ~0.43 < 0.8 gate).
- Other pool hosts (mn01, tony-omen, tony-dell, con01) are S3 with
  `qualification:false` — fast-track S3->S4 IS possible there; the 7
  staged s4 envelopes (5 evidence + 2 drills, card
  branch-code-s4-evidence-ladder) only need target_host re-pointed.
- Raised board request `phase-3-s4-artifact-write-is-mechanicall-73ec2a`
  with 4 options; recommended fasttrack-clean-host on mn01. idc02's
  rollback->S2 recommendation is flagged as a separate Tony decision.
- Stale inflight markers on idc02 (3 orphaned opencode-pilot markers
  from 2026-12-19/22, dead PIDs) would also have blocked fast-track —
  noted, not touched (moot while qualification refuses anyway).

### Phase 4 — S5 branch-code: repo-side enablement DONE (inert until S5)

- `evals/opencode-lane/profiles/branch-code/profile.yml`:
  `status: disabled -> enabled`; `model.default ->
  litellm/or-deepseek-v4-flash` (Tony's pick on request
  s5-branch-code-model-pick — already in STRONG_MODELS + PRICE_TABLE
  + litellm model_list). `unattended` stays **false**: every
  unattended admission path still denies (`profile_not_unattended`),
  `stages:[S5]` keeps it off all current hosts — zero live effect
  until an S5 host exists + deliberate unattended flip after a
  supervised pilot (OPS-1030 checklist order preserved).
- Tests updated (5 spots across test_opencode_profiles.py +
  test_lane_gate.py): disabled-state guards now assert
  enabled+unattended:false; deny-path coverage kept. Envelope
  p5-branch-code-disabled.yaml comment updated (deny reasons changed,
  filename kept for reference stability).
- 186 devnest tests pass. One failure
  (`IndependentReview::test_bad_finalization_does_not_hide_safety_rollback`)
  fails identically on clean master — pre-existing, unrelated to
  this diff (verified via stash).

## Result

Phase 5: DONE — legs restored, deployed, verified live.
Phase 4: partial — profile enabled + model picked + verifier already
independent_devin; promote evidence (S4 jobs) + S5 stage promotion
remain gated behind Phase 3.
Phase 3: not-done — mechanically blocked (fast-track refused under
active qualification; review=rollback); escalated to Tony with
options. Nothing was promoted or demoted on any host.

spec_coverage:
  - item: "Phase 3 — S4 artifact_write: lane_gate promote evidence (5 verified write jobs + rollback drills) on idc02, then promote"
    status: not-done
    note: "fast-track refused (active qualification boundary, epoch-15); review()=rollback->S2 (22 safety failures/3 cards); OPS-3545 fix merged but moot; escalated via request phase-3-s4-artifact-write-is-mechanicall-73ec2a"
  - item: "Phase 4 — S5 branch-code: enable profile, pick strong-tier model, independent verifier + promote evidence"
    status: partial
    note: "profile status:enabled + model.default=litellm/or-deepseek-v4-flash committed; verifier already independent_devin; unattended stays false; promote evidence needs S4 first — gated behind Phase 3"
  - item: "Phase 5 — mint GEMINI_FREE_KEYS_07/_08, restore exhausted flash-free legs after ~07:00Z reset"
    status: done
    note: "keys minted+wired in prior attempts (merged); this attempt probed all 6 restored keys 200 post-reset, re-added legs to config, deployed to idc02, verified 200 via proxy; _06 401 dead-key finding reported"

## Verify

- `ssh idc02 'md5sum ~/.config/litellm/config.yaml'` ->
  f6f4680fb9949018e951dba75973d02f (== repo)
- `ssh idc02 'systemctl --user is-active litellm.service'` -> active
- proxy probe: POST http://100.123.163.11:4000/v1/chat/completions
  model=gemini-3.5-flash-free -> 200 (LITELLM_KEY from
  ~/.config/secrets/litellm-chaba.env)
- `python3 -c "import yaml;d=yaml.safe_load(open('stacks/idc02/litellm/config.yaml'));print(sum(1 for m in d['model_list'] if m['model_name']=='gemini-3.5-flash-free'))"` -> 10
- `python3 -m pytest tests/devnest/test_opencode_profiles.py tests/devnest/test_lane_gate.py -q` -> 186 pass + 1 pre-existing master failure
- `ssh idc02 'cd ~/CascadeProjects/chaba && python3 scripts/devnest/lane_gate.py review'` -> decision=rollback (the Phase 3 blocker evidence)
- Rollback Phase 5: `cp ~/.config/litellm/config.yaml.bak-20261229-restore6 ~/.config/litellm/config.yaml` on idc02 + restart litellm; repo revert of the phase-5 commit.
- Rollback Phase 4: git revert the phase-4 commit.

Trail: docs/ssot/jobs/ops/2026-12-29-opencode-lane-s4-blocker-phase5-restore.yml

lessons:
  - "lane_gate fast_track() hard-refuses whenever stage.json has a qualification boundary — and NOTHING ever clears st['qualification'], so any host that ever ran requalify (idc02, epoch-15) can never fast-track again; check `qualification` in stage.json BEFORE planning an attested promotion"
  - "idc02 litellm binds ONLY the tailnet IP 100.123.163.11:4000 — curl 127.0.0.1:4000 gets connection refused, not a litellm error; probe via the tailscale address"
  - "bash indirect expansion `${!var}` inside a function with `local key=\"${!1}\"` misfires on zero-padded names — env-probe loops should expand GEMINI_FREE_KEYS_$k directly, and 'EMPTY' results deserve a re-check before believing them"
  - "gemini free-key health is per-MODEL quota + upstream capacity: post-reset a key can be 200 on flash but the group still 503s under load — probe the exact upstream model, not the proxy alias"
  - "enabling a disabled-but-supervised profile is inert-by-design (unattended:false + stages:[S5] deny everywhere) — safe to land the repo half early; the test guards encode the OLD card's decision and must be updated with the flip, not deleted"
