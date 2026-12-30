# dispatch outcome — opencode-lane-promote-con01-lane-stage-s-f4f0d3

Dispatch ran on **mn01** (worktree host); all lane state is host-local on
**con01**, verified live over `ssh con01` (BatchMode, read-only probes +
`lane_gate.py admit`/`heartbeat`/`review` — no state mutated beyond a
heartbeat file the gate itself writes).

## Result: GOAL MET — no code change required (verification dispatch)

con01's opencode lane is at **S3** and queue-staged envelopes admit there.

Evidence (live, 2026-12-30 ~16:40 +07):

- `~/.local/state/opencode-lane/stage.json` on con01:
  `current_stage: "S3"`, `jobs_completed: {S0: 6, S3: 6}`,
  `review_due: 2027-01-05`. History: S0 init 2026-12-19 → S1 via lane_gate
  fixture-replay qualification → **S3 via operator fast-track 2026-12-23
  (by: tony, attestation sha256 862a2263…, per board request
  `con01-s1-canary-or-fasttrack` answer "Choose operator-assisted
  fast-track")**. `lane_gate.py fast-track` is the code path that was
  missing at spec time — it now exists and was used.
- Real S3 production-read-only jobs already ran on con01 (metrics.jsonl):
  `opencode-lane-con01-consumer-proof` x2 (2026-12-23, 2026-12-24,
  verifier_pass=true, artifact_landed=true), `monitor-cards-auto-close`,
  `set-session-intraday-jump-retest`, `opencode-doc-draft-pool-proof`,
  `search-source-usage-analytics` — i.e. the consumer proof the card was
  waiting for has landed twice.
- `lane_gate.py admit` probe on con01 with `OPENCODE_LANES=1` + fresh
  heartbeat for `evals/opencode-lane/jobs/s2-pilot-opsread-con01.yaml`
  (stage floor S2, `unattended: true`, task_class report, profile
  ops-readonly): **`admit: true`, stage S3, reasons []**. Without
  OPENCODE_LANES=1 it denies `env_gate` (expected — the runner exports it);
  without a heartbeat it denies `stale_heartbeat` (expected — heartbeat is
  written by the runner at claim time).
- `lane_gate.py review` on con01: `decision: hold`, sole reason =
  "1 safety-critical failure(s) confined to 1 card
  (opencode-doc-draft-pool-proof-20261228) — card/model problem, not lane
  unsafety". That card is back in `column: backlog`; the hold is pending
  its outcome, not a lane defect. Stage remains S3 (hold ≠ rollback).
- Host prereqs: `opencode-serve.service` active/running; timers
  `opencode-models-sync.timer`, `opencode-models-verify.timer`,
  `tool-events-emit-opencode.timer` all active/waiting;
  `~/.local/state/opencode-lane/inflight/` empty (no stuck claim).

## Side finding (already tracked, not carded again)

`opencode-models-sync.service` on con01 flapped today: rc=1 at 11:48 and
15:49 (+07), rc=0 at 08:48/09:51/10:49/12:51/13:48/14:48. Failure body:
`breaking: serve:…/opencode.json_route_missing` for `colab-gemma3`,
`gemini-3.1-pro-free`, `or-free-gemma31b` (serve-map entries with no
LiteLLM route). Intermittent, not lane-blocking (lane jobs verified
through it). Already owned by `job-auto-health-con01` (column: review),
which recorded the earlier 19–23 consecutive-failure streak since
2026-12-18 and its recovery. No new card filed — the sweep owns the
signal.

## spec_coverage

```yaml
spec_coverage:
  - item: "Goal: con01 opencode lane reaches S3 so queue-staged free_lane/paid_frontier envelopes admit (admit: floor<=stage, unattended read_only/report, quota)"
    status: done
    note: "stage.json S3 live on con01; admit probe admit=true for s2-pilot-opsread-con01; 6 real S3 jobs landed verified artifacts"
  - item: "S0->S1 rung: supervised read-only canary, OPENCODE_LANES=1, concurrency=1, human watches, >=1 canary 100% verified"
    status: partial
    note: "S0->S1 happened organically 2026-12-19 via lane_gate fixture qualification (6 jobs); the watched S1 canary never ran — superseded by Tony's fast-track answer"
  - item: "S1->S2 rung: five-job read-only pilot, verifier.type=independent_devin, 5/5 landed+verified"
    status: not-done
    note: "skipped by operator fast-track (Tony answer 2026-12-23); s2-pilot-*-con01 envelopes remain prefiled if ever needed"
  - item: "S2->S3 rung: 10-20 job sampled production-read-only lane, >=80% verified over >=10 jobs, 0 denials"
    status: partial
    note: "fast-tracked to S3 2026-12-23; post-promotion ledger has 6 S3 jobs all verifier_pass (one missing_artifact retry pair on search-source-usage is a job outcome, not a gate denial)"
  - item: "Promotion operator-gated via lane_gate review/promote; do not seed stage.json"
    status: done
    note: "no seeding — fast-track wrote history with operator attestation; ledger intact {S0:6,S3:6}"
  - item: "Prereq: OPENCODE_LANES=1 on con01"
    status: done
    note: "verified — admit env_gate passes with OPENCODE_LANES=1; opencode-serve active"
  - item: "Prereq: opencode-models-sync healthy (active+enabled, last Result=success)"
    status: partial
    note: "timer active+enabled; service flapped rc=1 x2 today (intermittent serve-map route_missing) — tracked by job-auto-health-con01, not lane-blocking"
  - item: "Prereq: KNB-2779 merged so staged cards route to con01"
    status: done
    note: "consumer-proof + 5 other cards claimed and completed lane jobs on con01 via the queue path"
  - item: "Open decision recorded: organic vs operator-assisted fast-track"
    status: done
    note: "Tony answered 2026-12-23: operator-assisted fast-track; applied same day via lane_gate fast-track with attestation"
```

## How to verify

```bash
ssh con01 'cat ~/.local/state/opencode-lane/stage.json'        # current_stage: S3
ssh con01 'cd ~/CascadeProjects/chaba && OPENCODE_LANES=1 \
  python3 scripts/devnest/lane_gate.py admit \
  evals/opencode-lane/jobs/s2-pilot-opsread-con01.yaml'       # admit: true (after heartbeat)
ssh con01 'cd ~/CascadeProjects/chaba && \
  python3 scripts/devnest/lane_gate.py review'                # hold — card-confined, not lane
```

Card comms posted with the same evidence. Parent spec-gap card
(`…-spec-gap`) already closed done on the same verification.

lessons:
- "This card was already resolved upstream: con01 hit S3 via lane_gate fast-track on 2026-12-23 (the 'missing code path' Tony's answer referenced now exists as `lane_gate.py fast-track` with operator attestation). Always live-check stage.json before planning ladder work — the spec-gap dispatch beat this one by ~8h."
- "lane_gate admit denies env_gate:OPENCODE_LANES!=1 and stale_heartbeat when probed by hand — run with OPENCODE_LANES=1 and `lane_gate.py heartbeat <job_id>` first; both are runner-side concerns, not lane defects."
- "lane_gate review 'hold' can be card-confined (one job's safety failure) while the stage stays S3 — read reasons[] before treating hold as a promotion problem."
- "opencode-models-sync on con01 flaps rc=1 on intermittent serve-map route_missing (3 stale routes); job-auto-health-con01 owns the signal — check it before filing a new card."
