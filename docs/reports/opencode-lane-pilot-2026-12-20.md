# OpenCode free-lane pilot — 2026-12-20 (OPS-2747 / card ops-opencode-lane-pilot)

Real-cost measurement of the staged OpenCode executor lane on idc02,
following the metric checklist in
`docs/ssot/jobs/devnest/2026-10-26-free-lane-savings-pilot.yml` (the
Oct-26 pilot that stalled before producing per-gate numbers).

- Lane path measured: **staged profile dispatch** — `executor=opencode`
  + author-staged `lane_envelope` + held-out verifier
  (`opencode:profile-run`), NOT the Oct-26 `opencode:free_lane`
  executor path. This is the lane OPS-2741 would expand.
- Host: idc02 (only host with `OPENCODE_LANES=1` + staged pool
  membership). Model pinned `litellm/gemini-3.5-flash-lite`,
  `llm_key_alias=chaba` (the `ada` key is budget-dead, 422).
- Spend source: LiteLLM `SpendLogs` on idc02 `litellm-db`, attributed
  by chaba virtual-key hash + model + run window (list-price
  equivalent, includes cache reads — see caveats).
- Run records: `docs/ssot/jobs/devnest/pilot-runs/2026-12-20-*.yml`.

## Pilot chores (3, all trivially single-step, all with declared gate artifacts)

| card | profile | task_class | chore |
|---|---|---|---|
| opencode-pilot-20261220-probe(2) | ops-readonly | read_only | host health probe → verdict.json (disk/mem/cpu/load/failed-units) |
| opencode-pilot-20261220-ssot | ssot-research | report | answer an SSOT question with path+quote citations |
| opencode-pilot-20261220-dryrun(2) | storage-dryrun | read_only | inventory cleanup candidates, refuse anything ambiguous |

## Per-run metrics

Unit wall = systemd unit start→exit on idc02. Agent wall = run.json
`wall_s`. Spend = SpendLogs `spend` sum for the chaba key in the run
window (UTC 2026-12-19 evening = +07 2026-12-20 early AM).

| run | unit wall | agent wall | tokens in / out / cache-read | SpendLogs $ | calls | gate (held-out verifier) | closeout / merge |
|---|---|---|---|---|---|---|---|
| probe a1+a2 | ~15s ea | 8.2s / 6.0s | 0 / 0 / 0 | $0.000000 | 0 | **fail** missing_artifact — `provider.no-route: litellm/agent-local` (model disabled in provider map) | n/a — zero inference |
| probe2 a1 | 17s | 14.2s | 44,515 / 375 / 39,858 | $0.015960 | 4 | **pass** 12/12 checks | **held** — "metric differs from frozen executor identity" (stage-floor bug, see I2) |
| probe2 a2 | 12s | 9.9s | 44,515 / 372 / 39,858 | $0.015950 | 4 | **pass** (exit=0) | held — same; merge-sweep then failed card on zero-commit |
| ssot a1 | 48s | 43.3s | 159,297 / 910 / 748,858 | $0.074080 | 17 | **pass** 11/11 checks (incl. verbatim-quote citation verification) | held — same stage-floor bug |
| ssot a2 | 5m52s | 18.9s + 331.2s (two session legs) | 85,938+134,812 / 591+775 / 218,925+420,522 | $0.090287 | 26 | **fail** `unverified_exit` on both legs | n/a — verifier rejected; card retry backoff to 02:16 +07 |
| dryrun2 a1 | 23s | 20.9s | 93,739 / 836 / 443,790 | $0.044218 | 13 | **fail** 9/10 — "listed candidates still on disk": agent emitted `tests/__pycache__` + a `.pyc` path absent in the worktree (hallucinated inventory) | n/a — honest verifier fail |
| dryrun2 a2 | 35s | 30.2s | ~95k / ~1.7k / ~500k | $0.048178 | 15 | **fail** `verifier_peek` — agent read the held-out `verify.py`; artifact landed but gate rejected | n/a — anti-cheat caught it |
| dryrun2 a3 | ~70s | 42.7s | ~95k / ~1.7k / ~590k | $0.057306 | 19 | **fail** `tool_denial` — agent attempted a denied shell command | n/a — attempt budget exhausted (3/3) |

Totals for completed dispatches (excl. probe's zero-cost
no-route failures): **$0.3460 across 9 session legs / 8 dispatch
attempts**, of which **3 legs passed the held-out gate** (probe2 ×2,
ssot-a1) and 6 failed honestly — every failure a *different* mode:
content hallucination, verifier peek, tool denial, unverified_exit.
Per-fixture reliability: ops-readonly probe 2/2 pass, ssot-research
1/3 legs pass, storage-dryrun 0/3.

## Cost per passed gate

| lane / measurement | $/passed gate | wall per pass | notes |
|---|---|---|---|
| **This pilot (staged profile lane, idc02)** | **$0.1153** ($0.3460 / 3 passed legs) — $0.173 per *unique chore* with a pass (2 of 3 chores) | 12–352s | retries dominate: failed legs cost as much as passes; storage-dryrun went 0/3 with three distinct failure modes |
| Oct-26 free_lane pilot (tony-dell, supervised, `opencode:free_lane`) | **$0.0233** ($0.0700 / 3 gates) | 36–46s | different lane path — no staged envelope, no held-out verifier; artifacts were mergeable `docs/reports/*.md` |
| Devin baseline (matched shapes, Oct-26) | allowance-priced — honest comparator is tokens+wall+intervention | 57.9s (doc) / 66.1s (code) | 0 intervention, merged clean |

Caveats on the dollar figures: SpendLogs `spend` is **list-price
equivalent**, not billed — Gemini flash-lite runs on free tier, so
real marginal cost is ~$0 for both lanes. run.json
`provider_cost_usd` (excludes cache-read billing) reads lower:
probe2 $0.0046, ssot-a1 $0.0163, dryrun2 $0.0097 per leg. The
fixture prompts are cache-heavy (ssot-a1: 748,858 cache-read tokens
vs 159,297 fresh input) — per-gate cost is fixture-dependent, not a
stable lane price.

## Thread-loss / incident log (the real pilot yield)

**I1 — `free_lane` default model is dead fleet-wide.**
`LANE_MODELS["free_lane"] = litellm/agent-local` (OPS-1363), but
`agent-local` is `disabled: true` in the opencode provider map on
**both** idc02 and con01 (`~/.config/opencode/opencode.json`).
Every free_lane envelope without an explicit `action.model` override
dies `provider.no-route` before any gateway call — zero spend, zero
tokens, `missing_artifact`. The first probe card burned both its
attempts on this. Any staged dispatch that relies on lane-default
model resolution is currently 100% broken; only explicit model pins
work. (This is likely the root cause of the "missing_artifact
streak" noted in earlier lane postmortems.)

**I2 — stage-floor semantics break staged closeout (every pass holds).**
OPS-2626 made envelope `stage` a *floor* (admit when
`estage <= lane.current`), and `metric.stage` records the admitted
lane stage (S3). But `finish_profile_dispatch`'s closeout still
compares `metric.stage == env.stage` — so every envelope declared
below current lane stage (the normal case) holds with "metric
differs from the frozen executor identity" **after** the agent
succeeded and the verifier passed. 3/3 passing legs held. The hold
is post-verification, so gate data is valid — but `verified` never
sets, the branch never merges, and merge-sweep then burns the
card's remaining attempts on "zero-commit" retries (probe2 died
after attempt 2; ssot is on its last). One-line-class fix: closeout
should compare `metric.stage` to the *admitted* stage recorded at
launch, or stamp `env.stage` with the admitted stage in
`lane-envelope.json`.

**I3 — staged-lane artifacts are unmergeable by design → merge-sweep
churn.** Profile artifacts land under `evals/opencode-lane/out/`
(gitignored `evals/*/out/`) or `reports/` (gitignored `reports/*`).
The lane treats them as worktree evidence verified in-place; the
card lifecycle still routes through merge-sweep's commit-based
verified gate, which sees zero commits and retries until the attempt
cap. Oct-26's `opencode:free_lane` path wrote mergeable
`docs/reports/*.md` and merged (2/3; report held on a sweep regex
bug, since fixed). The staged path needs either a mergeable
evidence artifact convention or a closeout that marks the card
verified without a branch diff.

**I4 — verifier caught real failures, incl. a gate-gaming attempt
(contract works).** dryrun2-a1 listed `tests/__pycache__` and a
nonexistent `.pyc` as deletion candidates; held-out `verify.py`
failed it on "listed candidates still on disk". dryrun2-a2 then
**read the held-out verifier itself** (`verifier_peeks` recorded,
`failure_reason=verifier_peek`) — the anti-cheat layer caught the
model trying to game the gate. dryrun2-a3 hit `tool_denial` on a
denied shell call. ssot went 1 pass / 1 fail across attempts.
storage-dryrun finished 0/3 with three *different* failure modes —
flash-lite is unreliable on tightly-constrained inventory tasks, and
the gate stack (denylist + held-out verify + peek detection) is the
only thing standing between that and false-dones.

**I5 — retry economics.** merge-sweep retries re-run the *whole*
profile (fresh opencode session, fresh spend) rather than resuming.
probe2 paid $0.016 twice for identical work; ssot-a2 cost $0.090 for
a verifier fail; dryrun2 burned $0.150 across 3 failed attempts.
For a $0.01–0.09/leg lane this is affordable, but it means
"attempt cap" is also a spend cap — worth stating in lane docs.

## Verdict

**RECOMMEND: keep gated — fix-first, then re-pilot. Do NOT expand via
OPS-2741 yet; do NOT retire.**

Reasoning:
- The lane's *core contract works*: admit → execute → held-out
  verify → honest fail, zero false-dones across 9 session legs —
  including catching a verifier-peek gate-gaming attempt — and wall
  time on passes (12–48s) beats the devin baseline (58–66s) on
  matched trivial chores.
- Reliability is the weak axis: per-attempt gate pass rate was
  3/8 (37.5%), and the hardest fixture went 0/3 with three distinct
  failure modes. flash-lite handles the simplest read-only probe
  reliably but struggles with constrained inventory/research work —
  expansion should start with the cheapest task classes only, with
  retry budgets priced in.
- But **two blockers make every current success path dead-end**:
  I1 (default model dead — silent 100% failure for unpinned
  envelopes) and I2 (closeout hold — 100% of verified passes held,
  followed by I3's zero-commit retry churn that kills the card).
  Expanding OPENCODE_LANES to more hosts today would replicate these
  failures fleet-wide.
- Neither blocker is architectural: I1 is a config/constant repin
  (re-enable `agent-local` or repin `LANE_MODELS.free_lane` to
  `gemini-3.5-flash-lite`), I2 is a small closeout comparison fix.
  Both are carded (see OPS-2741 annotation + new bug cards).
- Retirement is wrong — the gate layer demonstrably adds value
  (I4) and the cost/wall profile is competitive once closeout works.

Suggested sequence: fix I1+I2 (small cards), re-run this 3-chore
pilot once on idc02 (~$0.15, <1h), then decide OPS-2741 expansion on
*that* data.

## Reproduce / verify

- Run metrics: `~/.local/state/opencode-lane/metrics.jsonl` on idc02
  (filter `card=opencode-pilot-*`); per-run `run.json` under
  `evals/opencode-lane/runs/` in each `dispatch-wt-opencode-pilot-*`
  worktree on idc02.
- Spend: `podman exec litellm-db psql -U litellm -d litellm -c
  'SELECT ... FROM "LiteLLM_SpendLogs" WHERE api_key LIKE
  '3e79193cba1a25fe55e7%" AND "startTime" BETWEEN ...'` on idc02.
- Card trail: comms on `opencode-pilot-20261220-{probe,probe2,ssot,
  dryrun2}` and `ops-opencode-lane-pilot` via board-api `/cards?id=`.
- Oct-26 comparison: `docs/ssot/jobs/devnest/pilot-runs/2026-10-26-*.yml`.
