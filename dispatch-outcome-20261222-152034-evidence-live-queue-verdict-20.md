# Dispatch outcome — opencode-lane-idc02-s3-quota-exhausted-2-0ec954

Date: 2026-12-22, host con01, branch `dispatch/20261222-152034-evidence-live-queue-verdict-20`

## What was found

- idc02 `~/.local/state/opencode-lane/stage.json` `jobs_completed.S3=20` audited
  against `metrics.jsonl` (snapshot pulled to `/tmp/lane-audit/`). Current epoch
  began 2026-12-19T04:14Z requalify (ledger_bytes=985206). In-epoch: 38 S3
  records, 25 `_executed` records / 23 unique executed job_ids — all legitimate
  token-consuming runs (opencode-pilot probe2/ssot/dryrun2 + 3 timer-alert
  ops-readonly jobs). **Zero infra-death pollution** since the OPS-2626
  `_executed` gate. Counter under-counts vs unique ids (~3 gap) — conservative,
  not polluted.
- Root cause is not the count, it is the cap semantics: `STAGES.S3.quota=20`
  was sized as the promotion *sample* bound (promote_gate min_jobs=10,
  "10-20 sampled jobs"). Decision C (OPS-2610) made S3 the terminal
  operational stage, and `jobs_completed` only resets on requalify — so the
  sample bound degenerated into a **lifetime cap**. Hit 20/20 on 2026-12-22 →
  every staged free_lane claim denied `quota_exceeded:S3 did 20/20` → fleet
  opencode claim capacity = 0.

## What was done

1. **Audit** — done, evidence above; count legitimate, pollution ruled out.
2. **Decision** — `quota` was a climb-bound misapplied as steady-state cap.
   Fix: `STAGES.S3.quota: 20 -> None` in `scripts/devnest/lane_gate.py` (same
   uncapped semantics as S4/S5). Recorded in
   `docs/ssot/jobs/devnest/2026-12-22-opencode-lane-s3-steady-state-quota.yml`.
   Verified locally against a byte-copy of idc02's stage dir via
   `OPENCODE_LANE_STATE`: quota=20 reproduces the denial, quota=None →
   `admit=true` for the real `opencode-pilot-20261220-ssot` envelope.
3. **Applied** — committed `a8fcfd65f1c` on the dispatch branch (merge-sweep
   lands it; idc02 chaba-repo-sync picks it up). For immediate relief before
   deploy, ran audited `lane_gate.py quota-correct S3 -20` on idc02 →
   `jobs_completed.S3: 20 -> 0` with a full history entry citing this card.
   This corrects the admission throttle only — promotion evidence
   (metrics.jsonl + committed promotion-review pairs) is untouched;
   `jobs_completed` resets every requalify by design.
4. **Verified live** — `/queue` flipped within ~90s: idc02 verdict went from
   `quota_exceeded:S3 did 20/20` to claim; card
   `opencode-pilot-20261220-ssot` is **running** on idc02 as
   `devin-task-opencode-pilot-20261220-ssot-1797927996` (confirmed ~15:27 +07).

## Side findings

- `devin-lane-rate-limit-governance` hold is **by design, not a bug**: mutating
  class → no stageable opencode envelope (S3 admits read_only/report only,
  per classifier-staging-impossible-envelopes). Needs an `executor=devin` pin.
- Latent: `STAGES.S3.promote_gate` still active → weekly review can still
  recommend promote→S4. Promote is operator-gated (no auto-promote timer), so
  advisory only; flagged as possible follow-up if decision C should be coded
  as terminal (`promote_gate=None`).

## How to verify

- `curl -s https://idc03.taila0626a.ts.net:10000/queue` →
  `opencode-pilot-20261220-ssot` shows `status: running, host: idc02`.
- `ssh idc02 'python3 -c "import json;print(json.load(open(\"/home/tony/.local/state/opencode-lane/stage.json\"))[\"jobs_completed\"])"'`
  → `S3: 0`; `history[-1]` carries the quota-correction audit reason.
- `git show a8fcfd65f1c` → `STAGES.S3.quota: None` + dated comment.

spec_coverage:
  - item: "(1) audit idc02 stage.json jobs_completed.S3=20 vs metrics.jsonl; classify executed/verified/failed; decide legitimate vs polluted"
    status: done
    note: "25 executed records / 23 unique job_ids in epoch, all real token-consuming runs; counter under-counts; zero pollution — evidence in job doc + card comms"
  - item: "(2) decide steady-state quota question (lifetime cap vs raise/remove) via git blame + runbook + ops-lane-quota-math-docs"
    status: done
    note: "quota was promotion-sample bound; S3 terminal per decision C OPS-2610 → set quota=None; rationale in docs/ssot/jobs/devnest/2026-12-22-opencode-lane-s3-steady-state-quota.yml"
  - item: "(3) apply decided fix and verify staged free_lane card claims on idc02 via /queue verdict flip"
    status: done
    note: "quota-correct S3 -20 audited on idc02 + code fix committed; /queue flipped quota_exceeded→claimed→running (unit devin-task-opencode-pilot-20261220-ssot-1797927996)"
  - item: "verify whether devin-lane-rate-limit-governance staging refusal is also a bug"
    status: done
    note: "not a bug — mutating class correctly gets no staged envelope; needs executor=devin pin (noted on card)"

lessons:
  - "lane_gate stage quotas are PER-EPOCH climb bounds that only reset on requalify — at a terminal stage (S3 post-decision-C) any finite quota silently becomes a lifetime cap; terminal stages must carry quota: None like S4/S5."
  - "jobs_completed is the admission throttle, NOT promotion evidence — metrics.jsonl + committed *-promotion-review.* pairs are the evidence; audited quota-correct on the counter does not falsify promotion math."
  - "/queue verdicts are pushed per-host by runner-agents ~60s cadence — after a host-local lane state fix, re-fetch /queue after ~90s to see the flip; no restart needed."
  - "quota_exceeded denials name only the quota reason when it is the sole blocker — a single-reason verdict means heartbeat/provider/concurrency all passed; check verdicts.idc02.reason before assuming other gates."
