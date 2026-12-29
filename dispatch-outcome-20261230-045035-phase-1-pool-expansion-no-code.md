# dispatch outcome — opencode-lane-capacity-expansion (OPS-3530), attempt 13

Card: opencode-lane-capacity-expansion-grow-ca-9b8d90
Branch: dispatch/20261230-045035-phase-1-pool-expansion-no-code
Date: 2026-12-30 (~21:55Z / 04:55+07), host: con01

## What this attempt did

Verification pass only — no source changes. All implementable phases
were landed by attempts 4/5/9/10/11 (merged to master through
6f402834, 9fedd50, afa5a16, d284bd2); attempt 12 (mn01) re-verified and
wrote an outcome doc that failed the merge gate on a flaky
`test_claim_cycle_races` test and stayed stranded on
`origin/dispatch/20261230-015922-phase-1-pool-expansion-no-code`
(outcome-doc-only diff, b5ee1e1). This run re-verified every phase
live, confirmed the stranded doc's conclusions (with one correction —
see Phase 5), and re-checked the two remaining human gates.

## Live state verified this session (fresh, ~21:50Z)

- **Lane stages** (`~/.local/state/opencode-lane/stage.json` via ssh):
  - idc02 = **S3** (jobs_completed S3=52; last reviews all "rollback"
    from the OPS-3545 dryrun storm window — promotion gate still
    poisoned until Tony's fast-track)
  - con01 = **S3** (local; S3=6, Tony fast-track attestation 862a2263)
  - mn01 = **S3** (S3=6)
  - tony-omen = **S3** (S3=6)
  - tony-dell = **S3** (S3=0 jobs — promoted, no jobs yet)
  - idc03 = no lane state (not a pool member — expected)
- **Pool env**: `OPENCODE_STAGED_LANE_HOSTS=
  idc02,con01,mn01,tony-omen,tony-dell` live in runner-agent
  Environment on all five hosts (systemctl show verified per-host);
  `OPENCODE_LANES=1` + `OPENCODE_BIN` present everywhere.
- **Queue**: 18 backlog cards carry `action.lane_envelope`
  (executor=opencode): 17× ops-readonly + 1× doc-draft, all stage<=S3,
  task_class read_only/report — claimable by any S3 host (envelope
  stage is a floor). Phase-1 done-condition (>=3 hosts) exceeded:
  S3 jobs_completed on 4 hosts (idc02=52, con01=6, mn01=6, omen=6).
- **Phase 5 keys**: `GEMINI_FREE_KEYS_01..10` all populated
  (len=53, values never read) in `~/.config/secrets/mddb-gemini.env`
  on BOTH idc02 and idc03. idc02 live litellm config wires _07/_08
  into flash-free (lines ~85/94) and flash-lite-free (~166/175) and
  gemini-3.1-pro-free (~284/293) legs; repo `stacks/idc02/litellm/
  config.yaml` matches live (flash-free narrowed to _05.._08 per
  d284bd2).
- **Upstream probe (fresh)**: `gemini-3.5-flash` on FREE_KEYS_01 →
  curl 000 (20s timeout, consistent with the ongoing 503/timeout
  degradation); `gemini-3.5-flash-lite` on _01 → HTTP 200. The
  flash-free restore of _01.._04/_09/_10 is still correctly gated —
  ~07:00Z quota reset is ~9h away.
- **Phase 4 profile**: `evals/opencode-lane/profiles/branch-code/
  profile.yml` = `status: enabled`, `unattended: false`,
  `stages: [S5]`, `verifier: independent_devin`,
  `model.default: litellm/or-deepseek-v4-flash` (Tony's answered
  cheap-strong pick). Enabled but unservable — no host at S5.

## Phase 6 audit (re-run, unchanged conclusion)

Grepped all card-producing scripts for `"executor": "devin"` pins in
`/card` payloads. Three producers pin devin; all pin CORRECTLY —
none of their cards fit the S3 read_only/report window:

| producer | card class | why the pin stays |
|---|---|---|
| scripts/ops/conformance-frontier.py:584 | conformance-sweep | writes `docs/reports/conformance/verdicts/*.json` — `docs/reports/` only enters `STAGE_ALLOWED_ROOTS` at **S4**. Unpinning now would mass-produce envelopes that fail admission (the wrong_stage plague). Correctly sequenced behind Phase 3. |
| scripts/lessons-audit.py:303 | lesson-polish | Fable polish pass mutates lesson files — mutating/code-intent, not read_only/report. |
| scripts/trading/trl_stage.py:337 | TRL lifecycle | runs validate/gate code paths — branch_code-class, needs S5. |

No-pin producers verified clean: triage-timer-alert-batch.py,
retry-storm-watch.py, job-emit.py, auto_dispatch_batch.py,
timer-sentinel set no executor (classifier routes at queue time).
Board-api `executor: devin` hits are test fixtures. Zero eligible
producers → audit is the deliverable, no code change warranted.

## Phase 3 / Phase 4 gate status

- Tony answered request `phase-3-s4-unblock-ops-3545-tool-denial-
  d992f7` at 04:31+07: **"tony-fasttrack — I run lane_gate
  fast-track S3->S4 on idc02 myself."** OPS-3545 fix (a240b8aa)
  merged ~21h ago. As of 21:53Z idc02 stage.json still reads S3 —
  the fast-track has not landed yet (or is in flight). Phase 3
  remains Tony-owned; spec-gap card
  `opencode-lane-capacity-expansion-grow-ca-9b8d90-spec-gap` (column
  review) carries the remainder.
- Phase 4 (S5 branch_code unattended flip + promote evidence)
  follows S4; model pick on record = litellm/or-deepseek-v4-flash.

## spec_coverage

```yaml
spec_coverage:
  - item: "Phase 1 — promote mn01+tony-omen S0->S3 via lane_gate fast-track; OPENCODE_STAGED_LANE_HOSTS on all four; staged envelopes claimable on >=3 hosts"
    status: done
    note: "re-verified 21:50Z: S3 on all 5 pool hosts (superset incl. tony-dell); env live fleet-wide; S3 jobs_completed on 4 hosts; 18 claimable backlog envelopes"
  - item: "Phase 2 — widen STAGED_LANE_PROFILES to enabled S3-fitting profiles; queued read-only cards stop falling back to executor=devin"
    status: done
    note: "8-profile set live in dispatch_repos.py:956 + runner-agent.py:4571 (doc-draft, info-find, mddb-sequence, gs-capture-eval admitted; ops-remote-read/proposal-only excluded w/ verified justification); classes+guards unchanged"
  - item: "Phase 3 — S4 artifact_write: lane_gate promote evidence (5 verified write jobs + rollback drills) on idc02, then promote"
    status: not-done
    note: "idc02 still S3 at 21:53Z; Tony claimed the fast-track himself at 04:31+07 — in flight or pending; remainder on spec-gap card (review)"
  - item: "Phase 4 — S5 branch_code: enable profile, pick strong-tier model, independent verifier + promote evidence"
    status: partial
    note: "profile enabled supervised-only (unattended:false, stages:[S5], independent_devin verifier, deepseek default = Tony's pick); unattended flip + S5 promotion await Phase 3"
  - item: "Phase 5 — mint GEMINI_FREE_KEYS_07/_08 in new AI Studio projects; restore exhausted _01.._04/_09/_10 flash-free legs after ~07:00Z reset"
    status: partial
    note: "CORRECTION vs attempt-12's 'done': keys minted+wired (01..10 live on idc02+idc03) but the flash-free RESTORE is not done — live+repo still narrowed to _05.._08 and upstream gemini-3.5-flash on _01 still fails (probe 21:52Z); restore gated on ~07:00Z reset + health proof"
  - item: "Phase 6 — audit auto-queue producers pinning executor=devin; leave executor unset where eligible"
    status: done
    note: "re-audited: 3 devin pins (conformance-frontier, lessons-audit, trl_stage) all on ineligible work; zero unpin changes warranted"
```

## How to verify

- `ssh <host> 'cat ~/.local/state/opencode-lane/stage.json'` →
  current_stage per host
- `ssh <host> 'systemctl --user show runner-agent.service -p
  Environment'` → OPENCODE_STAGED_LANE_HOSTS
- `curl -s https://idc03.taila0626a.ts.net:10000/cards` → filter
  `action.lane_envelope` for staged pool cards
- Attempt-12's stranded doc (same conclusions, Phase 5 overstated):
  `origin/dispatch/20261230-015922-phase-1-pool-expansion-no-code`

lessons:
- [opencode-lane-capacity] A verification-pass dispatch still needs a
  fresh live probe before copying "done" forward — attempt-12 marked
  Phase 5 done but the flash-free leg restore was still gated (upstream
  503); the ~07:00Z reset hadn't happened. Re-probe upstream before
  declaring quota phases complete.
- [opencode-lane-capacity] Merge-gate flakes (test_claim_cycle_races)
  can strand an outcome-doc-only branch for a day; the doc content is
  recoverable from origin/<branch> — check `git ls-remote` before
  rewriting verification from scratch.
- [opencode-lane-capacity] Tony answering "tony-fasttrack — I run it
  myself" on a board request does NOT move stage.json by itself; the
  card stays open until the operator actually runs lane_gate — check
  the state file, not the answer, before marking Phase 3 done.
