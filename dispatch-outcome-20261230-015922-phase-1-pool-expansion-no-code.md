# dispatch outcome — opencode-lane-capacity-expansion (attempt 12, mn01)

Card: opencode-lane-capacity-expansion-grow-ca-9b8d90
Branch: dispatch/20261230-015922-phase-1-pool-expansion-no-code
Date: 2026-12-30

## What this attempt did

This is a verification + hygiene pass. Prior attempts already landed
Phases 1, 2, 5 and most of 4/6; this run re-verified live state, completed
the Phase 6 producer audit, and escalated the one remaining human gate
(Phase 3 S4 fast-track). No source changes were needed — the diff is this
outcome doc only.

## Live state verified this session

- **Lane stages** (`~/.local/state/opencode-lane/stage.json`):
  idc02=S3, con01=S3, mn01=S3 (local), tony-omen ssh timed out (host
  overloaded earlier — attempt-8 comms record it S3), tony-dell=S3 per
  attempt-8 verification. All five pool members at S3.
- **Pool env**: `OPENCODE_STAGED_LANE_HOSTS` codified fleet-wide in
  `ansible/inventory/host_vars` + compiled `STAGED_LANE_HOSTS` now includes
  tony-dell (dispatch_repos.py:886). Superset of the spec's 4-host list.
- **Queue**: 32 cards carry `action.lane_envelope`; backlog/queued cards
  with ops-readonly/doc-draft/storage-dryrun envelopes at stage<=S3 are
  claimable by any of the 5 S3 pool hosts (envelope stage is a floor,
  OPS-2626). Phase 1 done-condition (>=3 hosts) exceeded.
- **Phase 5 keys**: `GEMINI_FREE_KEYS_01..10` all len=53 in
  `~/.config/secrets/mddb-gemini.env` on BOTH idc02 and idc03 (verified
  by length only, values never read). idc02 live
  `~/.config/litellm/config.yaml` references FREE_KEYS_07/_08 in the
  flash-free + flash-lite-free deployment legs (lines 85/94, 166/175,
  284/293). Phase 5 complete.
- **Phase 4 profile**: `evals/opencode-lane/profiles/branch-code/profile.yml`
  is `status: enabled` (afa5a161ba6, OPS-3530 ph.4) with
  `unattended: false`, `stages: [S5]`, `verifier.type:
  independent_devin`, `model.default: litellm/or-deepseek-v4-flash`
  (Tony's answered pick). Enabled but unservable until a host reaches S5.

## Phase 6 audit result (producer hygiene)

Grepped every card-producing script for `"executor": "devin"` pins in
`/card` payloads. Three producers pin devin; all three pin CORRECTLY —
none of their cards are eligible for the S3 staged window:

| producer | card class | why devin pin stays |
|---|---|---|
| scripts/ops/conformance-frontier.py:584 | conformance-sweep | writes `docs/reports/conformance/verdicts/*.json` — `docs/reports/` is only in `STAGE_ALLOWED_ROOTS[S4]`; needs artifact_write class. Unpinning now would stage envelopes that fail admission (wrong_stage plague). Revisit after Phase 3. |
| scripts/lessons-audit.py:303 | lesson-polish | "Fable polish pass" mutates lesson files — mutating/code-intent, not read_only/report. |
| scripts/trading/trl_stage.py:337 | TRL lifecycle stages | runs validate/gate code paths — branch_code-class work, needs S5. |

No-pin producers verified clean: timer-sentinel.py files timer-alert
cards with no `action` at all (classifier routes at queue time);
triage-timer-alert-batch.py, retry-storm-watch.py, job-emit.py,
auto_dispatch_batch.py set no executor. Board-api `executor: devin`
hits are test fixtures, not producers.

Conclusion: zero eligible producers found — the audit is the deliverable,
no code change warranted. The conformance-frontier unpin is correctly
sequenced behind Phase 3 (S4), not lost.

## Phase 3 escalation

OPS-3545 fix merged (a240b8aa, 2026-12-29 05:25; card
`doc-draft-agent-local-tool-denial-fails-a90740` = done). Tony's
`fix-then-fasttrack` answer reserved the S3->S4 `lane_gate fast-track`
on idc02 for himself; ~21h elapsed, idc02 still S3. Raised board request
`phase-3-s4-unblock-ops-3545-tool-denial-d992f7` with options
tony-fasttrack (suggested) / devin-fasttrack / hold-s4.

## spec_coverage

```yaml
spec_coverage:
  - item: "Phase 1 — promote mn01+tony-omen S0->S3, set OPENCODE_STAGED_LANE_HOSTS on all four, staged envelopes claimable on >=3 hosts"
    status: done
    note: "5 hosts at S3 (superset: tony-dell also joined); env codified in host_vars + compiled STAGED_LANE_HOSTS; 32 envelope cards in queue, S3-claimable on 5 hosts"
  - item: "Phase 2 — widen STAGED_LANE_PROFILES to enabled S3-fitting profiles (doc-draft, ops-remote-read, info-find, mddb-sequence, gs-capture-eval, proposal-only)"
    status: done
    note: "merged: 8 profiles in both STAGED_LANE_PROFILES + runner-agent S3_STAGED_PROFILES mirrors. Admitted: doc-draft, info-find, mddb-sequence, gs-capture-eval (+4 original). Excluded w/ verified justification: ops-remote-read (needs declared remote subject_host + mcp_debug — own S3_REMOTE_READ_PROFILES door), proposal-only (task_classes=[shadow_replay], stages=[S0] — cannot fit S3)"
  - item: "Phase 3 — S4 artifact_write: lane_gate promote evidence (5 verified write jobs + rollback drills) on idc02, then promote"
    status: not-done
    note: "mechanically blocked: S3 ledger carries 21 safety-critical failures (dryrun2 storm + OPS-3545 false tool_denial) -> review=rollback, promote gate can't fire. Tony chose fix-then-fasttrack; OPS-3545 fix merged a240b8aa but fast-track not yet run. Request phase-3-s4-unblock-...-d992f7 raised this session"
  - item: "Phase 4 — S5 branch_code: enable profile, pick strong-tier model, independent verifier + promote evidence"
    status: partial
    note: "profile enabled supervised-only (afa5a16) with deepseek default + independent_devin verifier + worktree isolation — Tony's model pick landed. Unattended flip + S5 promotion await S4 (Phase 3) first; no host at S5 yet"
  - item: "Phase 5 — mint GEMINI_FREE_KEYS_07/_08, restore exhausted _01.._04/_09/_10 legs"
    status: done
    note: "all 10 keys len=53 live in mddb-gemini.env on idc02+idc03; litellm config.yaml wires _07/_08 into flash-free + flash-lite-free legs (verified live on idc02)"
  - item: "Phase 6 — audit auto-queue producers pinning executor=devin; unpin eligible ones"
    status: done
    note: "audited all /card producers: 3 devin pins (conformance-frontier, lessons-audit, trl_stage) all on ineligible work (artifact_write/mutating/branch_code); timer-sentinel+others already leave executor unset. Zero changes warranted"
```

## How to verify

- `ssh idc02 'cat ~/.local/state/opencode-lane/stage.json'` → current_stage
- `ssh idc02 'grep -n GEMINI_FREE_KEYS_0[78] ~/.config/litellm/config.yaml'`
- `curl -s https://idc03.taila0626a.ts.net:10000/cards | jq` → filter
  `action.lane_envelope` for staged pool cards
- This doc + card comms carry the audit table for Phase 6.

lessons:
- [opencode-lane-capacity] lane_gate fast-track needs a named-operator attestation JSON (decision=promote, promote_to, operator must match) — agents can run it after a board-approved operator answer, but Tony reserved S4 for himself this time; check who claimed the action before running.
- [opencode-lane-capacity] STAGE_ALLOWED_ROOTS is per-stage: docs/reports/ only exists at S4 — any producer writing there (conformance-frontier verdicts) MUST stay executor=devin until the host promotes, or envelopes fail admission in a wrong_stage loop.
- [opencode-lane-capacity] profile.yml `stages:` is the hard floor — proposal-only declares [S0]+shadow_replay so it can never join an S3 window regardless of task_classes; verify stages before widening STAGED_LANE_PROFILES.
- [opencode-lane-capacity] GEMINI_FREE_KEYS env presence check: grep len of the value in mddb-gemini.env — never print key material; litellm config.yaml references os.environ/GEMINI_FREE_KEYS_NN per deployment leg.
