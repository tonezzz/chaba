# Dispatch outcome — 2026-12-22-150843-remainder-of-opencode-lane-ena

Card: `opencode-lane-enable-opencode-lanes-1-on-16be2f-spec-gap`
(remainder of `opencode-lane-enable-opencode-lanes-1-on-16be2f` /
KNB-2727; lane program parent KNB-2780). Third verify pass; ran on
mn01. Attempt 1 (14:04, on con01) exited 1 after posting recon;
attempt 2 (14:32, on mn01) verified + documented. This attempt
re-verified everything reachable via board-api + merged code (mn01
has no con01/idc02 ssh) and caught a state change earlier passes
missed: **idc02's S3 lane quota is now exhausted — fleet
executor=opencode claim capacity is zero.**

## What was done

1. **Re-verified the gate chain — unchanged.** con01 lane still S1;
   request `con01-s1-canary-or-fasttrack` still OPEN on KNB-2780
   (~5min human-watched canary vs fast-track vs hold). S1->S2 needs
   `human_minutes` on every canary — cannot be self-attested.
   mn01 confirmed `OPENCODE_LANES=1`+`OPENCODE_BIN` in runner-agent
   env but S0 (no stage.json) + non-pool — groundwork only.
   `STAGED_LANE_HOSTS={idc02,con01}` unchanged.

2. **NEW finding — idc02 S3 quota exhausted.** `/queue` ~15:10:
   staged card `opencode-pilot-20261220-ssot` (envelope pinned
   target_host=idc02) denied on idc02 with
   `quota_exceeded:S3 did 20/20` — `lane_gate.admit` vs
   `STAGES.S3.quota=20` (`scripts/devnest/lane_gate.py` ~313,657);
   counter `jobs_completed.S3` in idc02's stage.json, incremented
   per `_executed` run only. quota=20 was sized as the promotion
   sample but decision C made S3 terminal — the cap now bounds
   steady-state serving. idc02 was the ONLY host serving unattended
   staged claims, so fleet free_lane capacity = 0 right now.

3. **Filed OPS-3027** `opencode-lane-idc02-s3-quota-exhausted-2-0ec954`
   (queued, high): audit the 20-count vs metrics.jsonl, decide
   quota-correct vs `STAGES.S3.quota` bump vs accept-and-wait,
   verify a staged card claims again.

4. **Declare-verify symmetry:** updated
   `docs/ssot/infrastructure/ssot.audit.hosts.yml` idc02
   runner-agent note with the lane state; trail doc
   `docs/ssot/jobs/ops/2026-12-22-opencode-lane-spec-gap-r3-idc02-quota.yml`.

## Deliverables (this worktree)

- `docs/ssot/jobs/ops/2026-12-22-opencode-lane-spec-gap-r3-idc02-quota.yml`
- `docs/ssot/infrastructure/ssot.audit.hosts.yml` — idc02 lane note
- Board: OPS-3027 filed; progress + summary comms on the spec-gap card

## Result

Consumer proof is **not achievable in this dispatch** — it is gated
on TWO human/decision gates now: (a) OPS-3027 quota resolution for
idc02 (or con01 reaching S3), and (b) KNB-2780's open request —
Tony's ~5min watched S1 canary on con01, after which the S2 pilot
(5 prefiled envelopes × independent_devin) and S3 promotion run.
No code or config change can substitute: the S1 promote gate
requires recorded `human_minutes` and fabricating the watch would
falsify the qualification the ladder exists to prove.

Note for the sweep: this is the third consecutive verify-only pass.
Re-dispatching before BOTH gates move is a guaranteed no-op — the
unblockers are OPS-3027 (audit+decision) and Tony's answer/canary on
KNB-2780.

## How to verify

- `curl /queue` → `opencode-pilot-20261220-ssot` idc02 verdict
  `quota_exceeded:S3 did 20/20` (~15:10); con01 heartbeat fresh.
- KNB-2780 card `requests:` → `con01-s1-canary-or-fasttrack` open.
- OPS-3027 card exists, queued.
- This worktree: trail yml + audit note; commit on
  `dispatch/20261222-150843-remainder-of-opencode-lane-ena`.

spec_coverage:
  - item: "consumer proof — a real free_lane card claims on con01 (/queue claim + runner journal)"
    status: not-done
    note: "con01 lane still S1 (KNB-2780 14:10 on-host verify + admit() semantics): unattended staged envelopes deny supervised_required at S1 — only S3 admits. Gate = open request con01-s1-canary-or-fasttrack (human-watched canary, ~5min). NEW second gate: idc02 S3 quota 20/20 exhausted (OPS-3027) — even the previously-serving host admits nothing right now."
  - item: "done-condition: >=2 hosts fleet-wide serve executor=opencode; queued free_lane card claims on new host without manual routing"
    status: not-done
    note: "Serving count is 0, not >=2: idc02 S3 quota-capped (quota_exceeded live on /queue), con01 S1 supervised-only, mn01/omen OPENCODE_LANES=1 but S0+non-pool. 'Claims without manual routing' proven at plumbing level only (pool claim + admit probe defer cleanly on real cards) — no successful con01 claim possible until S3 + quota resolution."

lessons:
  - "lane_gate S3 quota=20 was sized as the promotion SAMPLE but decision C made S3 terminal — jobs_completed is cumulative per stage and resets only on requalification (drop to S0). A 'sample' cap silently became a lifetime serving cap; idc02 hit it ~3.5d after reaching S3."
  - "/queue verdicts expose per-host admit() denials live (quota_exceeded, supervised_required, target_host pin, OPENCODE_LANES=0) — the cheapest fleet lane-health surface; check verdicts not just heartbeats."
  - "quota_exceeded only surfaces on cards WITH a staged lane_envelope — unstaged free_lane cards defer earlier at 'no action.lane_envelope staged', so a quota-capped lane can hide behind unstaged cards."
  - "jobs_completed increments only for lane_gate._executed runs (zero-token infra deaths excluded, OPS-2626) — but failed-yet-executed runs (timeouts with tokens burned) still consume quota; audit before assuming pollution."
  - "Third consecutive verify-only dispatch on this card — when a spec-gap remainder is gated on a human-watched canary + an open board request, further auto re-dispatches are guaranteed no-ops; the card should park until KNB-2780/OPS-3027 move."
