# dispatch outcome — opencode-lane-capacity-expansion (OPS-3530), attempt 15

Card: opencode-lane-capacity-expansion-grow-ca-9b8d90
Branch: dispatch/20261231-000101-phase-1-pool-expansion-no-code
Date: 2026-12-30 ~17:00Z / 2026-12-31 00:xx+07, host: tony-macbook

## What this attempt did

1. **Recovered stranded attempt-14 work** — dispatch/20261230-052850
   (mn01, commit 48d3404) never merged: cherry-picked onto this branch
   (4524775). It carried the attempt-14 outcome doc; its
   stacks/idc02/litellm/config.yaml hunk was already satisfied by
   master, so only the doc landed from the pick.
2. **Phase 5 remainder EXECUTED — flash-free group is now all 10 keys.**
   Fresh direct generateContent probes on idc02 (~17:05Z, ~10h after
   the ~07:00Z daily-quota reset): gemini-3.5-flash HTTP 200 on EVERY
   key _01,_02,_03,_04,_06,_09,_10 (two attempts each; _02/_03 were
   curl-000 pre-reset, _06 had been rotated to a valid key — idc02
   secrets dir shows g06-blank/g06-mddb10 backups from 2026-12-30).
   Added the missing _02/_03 legs to `gemini-3.5-flash-free` in
   `stacks/idc02/litellm/config.yaml` (now 10 legs, numeric order),
   scp'd to live `~/.config/litellm/config.yaml` on idc02 (backup
   `config.yaml.bak-ops3530-20261230-1715`), restarted the litellm
   user unit, verified `/health/liveliness` 200 and a real
   `gemini-3.5-flash-free` chat completion HTTP 200 through the
   gateway.
3. **Re-verified all other phases live** (fresh probes this session).

## Live state verified this session (~17:00Z)

- **Lane stages**: `current_stage` in
  `~/.local/state/opencode-lane/stage.json` — idc02=S3 (S3 jobs=56),
  con01=S3 (7), mn01=S3 (6), tony-omen=S3 (7), tony-dell=S3 (0 jobs).
  idc03 has no lane state (not a pool member — expected).
- **Pool env**: `OPENCODE_STAGED_LANE_HOSTS=
  idc02,con01,mn01,tony-omen,tony-dell` live in
  `~/.config/systemd/user/runner-agent.service.d/staged-lane-pool.conf`
  on ALL FIVE hosts (ansible-managed drop-in; spec asked for 4,
  tony-dell is a superset).
- **Queue**: 17 backlog cards carry `action.lane_envelope`
  (executor=opencode): 15× stage-S1 report + 1× S1 read_only +
  1× S3 read_only (ada-opencode-approval-probe, ops-readonly) — all
  task_class ∈ {read_only, report} ⊂ STAGED_LANE_CLASSES, profiles ∈
  STAGED_LANE_PROFILES. Claimable by any S3 host; Phase-1 done
  condition (>=3 hosts) exceeded — S3 jobs_completed on 4 hosts.
- **Phase 2**: `STAGED_LANE_PROFILES` in
  scripts/board/dispatch_repos.py:971 now has 10 profiles
  (ops-readonly, ssot-research, storage-dryrun, paid-frontier-report,
  doc-draft, info-find, mddb-sequence, gs-capture-eval,
  ops-bounded-run, ops-bounded-report — the last two added 2026-12-30
  by OPS-3770/KNB-3778). STAGED_LANE_CLASSES=(read_only,report)
  unchanged; mutating/code-intent guards intact.
- **Phase 4**: `evals/opencode-lane/profiles/branch-code/profile.yml`
  = status:enabled, unattended:false, stages:[S5], verifier
  independent_devin, model.default litellm/or-deepseek-v4-flash
  (Tony's answered cheap-strong pick). Enabled but unservable — no
  host at S5.
- **Phase 5**: `GEMINI_FREE_KEYS_01..10` populated on idc02
  mddb-gemini.env (values never read); litellm gateway serves
  gemini-3.5-flash-free across all 10 legs, verified end-to-end.
  NOTE: stacks/idc03/litellm/config.yaml is a stale 6-key
  (_01.._04,_09,_10) config and idc03's litellm user unit is
  inactive — different/older deployment, out of Phase-5 scope.

## Phase 3 / Phase 4 gate status

- idc02 stage.json still reads **S3** at ~17:00Z — Tony's
  lane_gate fast-track S3->S4 (answered 2026-12-30 04:31+07:
  "tony-fasttrack — I run lane_gate fast-track S3->S4 on idc02
  myself") has NOT landed yet. Phase 3 remains Tony-owned; spec-gap
  card `opencode-lane-capacity-expansion-grow-ca-9b8d90-spec-gap`
  (column review) carries the remainder.
- Phase 4 unattended flip + S5 promotion follow S4.

## Phase 6 audit (carried from attempts 11/13/14, spot-reverified)

Same three `executor: devin` producer pins, all CORRECT — none fit
the S3 read_only/report window: conformance-frontier (needs S4
artifact_write roots), lessons-audit (mutates lesson files),
trl_stage (branch_code, needs S5). Zero unpin changes warranted.

## Commits this attempt

- 4524775 — cherry-pick of stranded attempt-14 outcome doc
  (dispatch-outcome-20261230-052850-phase-1-pool-expansion-no-code.md)
- <this commit> — flash-free _02/_03 legs + this outcome doc

## spec_coverage

```yaml
spec_coverage:
  - item: "Phase 1 — promote mn01+tony-omen S0->S3 via lane_gate fast-track; OPENCODE_STAGED_LANE_HOSTS on all four; staged envelopes claimable on >=3 hosts"
    status: done
    note: "re-verified 17:00Z: S3 on all 5 pool hosts; env drop-in live on all 5; 17 claimable backlog lane_envelopes; S3 jobs on 4 hosts"
  - item: "Phase 2 — widen STAGED_LANE_PROFILES to enabled S3-fitting profiles; queued read-only cards stop falling back to executor=devin"
    status: done
    note: "10-profile set live in dispatch_repos.py:971 (+ops-bounded-run/report since); classes+guards unchanged; read-only cards route executor=opencode"
  - item: "Phase 3 — S4 artifact_write: lane_gate promote evidence (5 verified write jobs + rollback drills) on idc02, then promote"
    status: not-done
    note: "idc02 still S3 at 17:00Z; Tony claimed the fast-track himself 04:31+07 — not yet run; remainder on spec-gap card (review)"
  - item: "Phase 4 — S5 branch_code: enable profile, pick strong-tier model, independent verifier + promote evidence"
    status: partial
    note: "profile enabled supervised-only (unattended:false, stages:[S5], independent_devin, deepseek default = Tony's pick); unattended flip + S5 promotion await Phase 3"
  - item: "Phase 5 — mint GEMINI_FREE_KEYS_07/_08; restore exhausted _01.._04/_09/_10 flash-free legs after ~07:00Z reset"
    status: done
    note: "keys minted+wired earlier; this session post-reset probes showed ALL 10 keys healthy on flash — restored _02/_03 legs (group now 10/10), deployed live idc02, litellm restarted, gateway chat probe 200"
  - item: "Phase 6 — audit auto-queue producers pinning executor=devin; leave executor unset where eligible"
    status: done
    note: "3 executor=devin pins all on ineligible work (conformance-frontier/lessons-audit/trl_stage); zero unpin changes warranted"
```

## lessons

- dispatch/20261230-052850 (attempt 14) stranded unmerged — its
  config work was already in master but the outcome doc was not;
  always `git branch -r | grep <prev-attempt-branch>` +
  `git merge-base --is-ancestor` before assuming prior work landed.
- Gemini free-key daily quota resets ~07:00Z; keys failing with
  curl-000/503 pre-reset can be fully healthy hours later — re-probe
  direct generateContent per-key before excluding legs.
- litellm on idc02 is a podman user unit bound to tailscale IP
  100.123.163.11:4000; after config scp + `systemctl --user restart
  litellm` it needs ~2-3min before liveliness/chat probes pass.
- mddb-gemini.env key _06 was silently rotated (g06-mddb10 backup
  2026-12-30) — the old "_06 returns 401" note in config comments
  was stale; re-probe before trusting recorded key-health notes.
