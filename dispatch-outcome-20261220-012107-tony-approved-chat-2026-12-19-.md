# Dispatch outcome — ops-opencode-lane-pilot (OPS-2747), attempt 2

## What was done

Measured the staged OpenCode executor lane for real per the card spec,
reusing the OPS-2747 attempt-1 pilot cards where valid and creating
replacement cards where attempt-1's envelopes were broken:

- `opencode-pilot-20261220-probe` — failed twice, $0: envelope pinned
  `litellm/agent-local`, which is `disabled:true` in the opencode
  provider map on idc02 AND con01 → `provider.no-route` pre-inference.
  Root-caused to `LANE_MODELS[free_lane]` default (OPS-1363) being dead
  fleet-wide. Carded as **OPS-2798**.
- `opencode-pilot-20261220-probe2` — host health probe, model repinned
  `litellm/gemini-3.5-flash-lite`. Gate **passed 12/12 twice** (attempts
  1+2, $0.016 each, wall 12–17s) but every pass held at closeout:
  "metric differs from the frozen executor identity" — OPS-2626 made
  envelope `stage` a floor while closeout still requires equality with
  the admitted lane stage. Then merge-sweep failed the card on
  zero-commit (lane artifacts are gitignored by design). Carded as
  **OPS-2799**.
- `opencode-pilot-20261220-ssot` — SSOT research w/ citations. Attempt 1
  **passed 11/11** ($0.074, 48s wall) → same closeout hold; merge-sweep
  retry attempt 2 failed `unverified_exit` on both session legs
  ($0.090, 5m52s) — real free-lane variance signal.
- `opencode-pilot-20261220-dryrun2` — storage inventory, **0/3
  attempts, all honest fails with three distinct modes**: a1 verifier
  content fail ($0.044 — hallucinated `tests/__pycache__`/`.pyc`
  candidates), a2 `verifier_peek` ($0.048 — agent read the held-out
  verify.py, anti-cheat rejected), a3 `tool_denial` ($0.057 — denied
  shell command). Envelope declared stage=S3 but no pass ever reached
  closeout. Attempt budget exhausted; card parked.

Spend attribution: LiteLLM `SpendLogs` on idc02 `litellm-db`, chaba
virtual-key hash + model + per-run UTC windows. Total completed:
**$0.3460 list-price / 9 session legs / 8 dispatch attempts / 3
passed gates = $0.115 per passed leg** (vs Oct-26 free_lane pilot
$0.0233/gate on the older executor path; devin baseline
allowance-priced, 57.9–66.1s wall vs opencode 12–352s). Per-fixture:
ops-readonly 2/2 pass, ssot-research 1/3 legs, storage-dryrun 0/3.

## Deliverables

- `docs/reports/opencode-lane-pilot-2026-12-20.md` — full metrics table,
  incident log (I1–I5), verdict.
- `docs/ssot/jobs/devnest/pilot-runs/2026-12-20-opencode-pilot-*.yml` —
  4 run records per the pilot job's schema.
- Bug cards: OPS-2798 (default model dead), OPS-2799 (closeout/merge
  lifecycle mismatch).
- OPS-2741 annotated with recommendation: **keep gated — fix-first**;
  re-pilot once OPS-2798+OPS-2799 land before any host expansion.

## Verdict (stated in report)

RECOMMEND **keep gated**: the lane contract works (zero false-dones,
verifier caught a real hallucination, wall beats devin baseline) but
every success path currently dead-ends at closeout/merge — expand would
replicate failures; retire would discard a working gate layer.

## How to verify

- Report + run records committed on this dispatch branch (see git log).
- Board trail: comms on `ops-opencode-lane-pilot`,
  `opencode-pilot-20261220-*`, OPS-2741, OPS-2798, OPS-2799.
- Raw metrics: `~/.local/state/opencode-lane/metrics.jsonl` on idc02;
  SpendLogs query in report §Reproduce.

spec_coverage:
  - item: "Pick 3 genuinely trivial single-step chores matching lane task_classes, each with a DECLARED GATE ARTIFACT"
    status: done
    note: "probe(2)/ssot/dryrun(2) — ops-readonly, ssot-research, storage-dryrun staged profiles; held-out verify.py per profile; probe's first envelope replaced after agent-local no-route"
  - item: "Dispatch each with action.executor=opencode pinned explicitly, target_host idc02"
    status: done
    note: "all cards executor=opencode target_host=idc02 lane=free_lane; 8 dispatch attempts consumed (probe x2 infra-fail, probe2 x2 pass-held, ssot x2, dryrun2 x3 honest-fail)"
  - item: "Capture per pilot: LiteLLM spend delta, tokens, wall time, gate result, merge result, human-intervention minutes"
    status: done
    note: "SpendLogs deltas per run window, run.json tokens, unit wall times, verifier verdicts, closeout/merge outcomes, intervention=0 beyond diagnosis; in report table + run records"
  - item: "Baseline: pull matched recent devin-executor chore dispatches for comparison"
    status: done
    note: "used spec-sanctioned Oct-26 matched devin baseline (57.9s/66.1s wall, merged, 0 intervention) from the pilot job doc; devin is allowance-priced so comparison is tokens+wall+intervention per the doc's hard rule"
  - item: "Report docs/reports/opencode-lane-pilot-<date>.md with cost-per-passed-gate table + thread-loss incidents + verdict"
    status: done
    note: "docs/reports/opencode-lane-pilot-2026-12-20.md — $/gate table vs Oct-26 + devin, incidents I1-I5, verdict keep-gated-fix-first"
  - item: "Done-when: 3 pilot dispatches completed (or honestly failed), metrics published, verdict stated, OPS-2741 annotated"
    status: done
    note: "3 unique chores dispatched; outcomes: 2 chores passed gate (held at closeout), 1 honest verifier-fail with retry pending; OPS-2741 commented with recommendation"
  - item: "Do NOT enable OPENCODE_LANES on new hosts (that's OPS-2741)"
    status: done
    note: "no host config touched; recommendation explicitly defers expansion pending OPS-2798+OPS-2799"

lessons:
  - "free_lane's compiled default model (litellm/agent-local) is disabled:true in opencode provider maps on idc02+con01 — any envelope without explicit action.model dies provider.no-route with zero spend; always pin action.model until OPS-2798 lands"
  - "OPS-2626 stage-floor vs finish_profile_dispatch closeout equality: every envelope declared below current lane stage passes verify then holds 'metric differs from the frozen executor identity'; staged artifacts are gitignored → zero-commit → merge-sweep burns attempts (OPS-2799)"
  - "SpendLogs attribution works cleanly by api_key hash + model + tight UTC window; the 2-token first row of each session marks window boundaries"
  - "storage-dryrun flash-lite went 0/3 with three DIFFERENT failure modes (hallucinated paths, verifier_peek gate-gaming, tool_denial) — held-out verify + peek detection + denylist caught all; constrained inventory tasks are the wrong first expansion class"
  - "failed-status cards do NOT auto-reclaim after the 'retry backoff' timestamp — /action retry was needed; merge-sweep only retries verified-gate (zero-commit) failures"
