# Dispatch outcome — 2026-12-22-143212-remainder-of-opencode-lane-ena

Card: `opencode-lane-enable-opencode-lanes-1-on-16be2f-spec-gap` (attempt 2/2;
remainder of `opencode-lane-enable-opencode-lanes-1-on-16be2f` / KNB-2727;
lane program parent KNB-2780). Attempt 1 (14:04, ran on con01) verified lane
state, raised the canary request, then exited 1 before writing an outcome —
this attempt ran on mn01 and completed the verification + documentation.

## What was done

Full re-verification of the two uncovered spec items from board-api +
merged code (mn01 has no con01 ssh; nothing on con01 was changed):

1. **Pool plumbing confirmed live.** `STAGED_LANE_HOSTS =
   {idc02, con01}` in `scripts/board/dispatch_repos.py` (KNB-2779 merged
   2026-12-21) with `runner-agent._staged_lane_hosts` lockstep mirror.
   Staging no longer pins `action.target_host` — any pool host may claim;
   the per-host `lane_gate.admit` probe at claim gates admission
   (`runner-agent.py` ~4244-4280 rebinds `env.target_host=HOST` for pool
   members). `/queue` 14:35 shows con01's runner-agent heartbeat fresh.

2. **Real-card proof the admit path works on con01.** Queue-staged card
   `timer-alert-tony-omen-ada-memory-staleness` (ops-readonly envelope,
   stage floor S1) deferred on con01 2026-12-21 16:24 with
   `supervised_required` — "the card stays queued until the lane
   stage/quota admits it … no attempt burned". Non-pool tony-omen
   deferred "not a member" the same minute. The OPS-2801 probe pattern
   repeating on a real card: claim routing + admit probe + clean defer
   all work; only the lane stage blocks.

3. **Lane stage re-confirmed S1** (attempt-1 on-host verify 14:10 +
   `lane_gate review` = HOLD, jobs_completed.S1 = 0). At S1 every
   unattended staged envelope denies `supervised_required`; at S2 they
   would deny `weak_verifier` (staged envelopes carry held_out_py
   verifiers, S2 requires independent_devin). Only S3 admits them —
   verified by admit() probe. mn01 (this host) confirmed
   `OPENCODE_LANES=1`+`OPENCODE_BIN` in runner-agent env but S0
   (no stage.json) and non-pool — groundwork only.

4. **The single blocker is already escalated — no duplicate request
   raised.** Request `con01-s1-canary-or-fasttrack` is OPEN on KNB-2780
   since 14:11 today (watched S1 canary ~5min vs operator fast-track vs
   hold; suggested = canary). The older spec-gap request was answered
   12-20 ("Tony watches the canary now") but the canary never ran.
   Path to done: canary → S2 (5 prefiled s2-pilot envelopes ×
   independent_devin verify) → S3 (10-20 sampled jobs) — the KNB-2780
   multi-session program.

## Deliverables (this worktree)

- `docs/ssot/jobs/ops/2026-12-22-opencode-lane-con01-consumer-proof-gate.yml`
  — full verification trail: live state, evidence pointers, path_to_done,
  done-condition assessment.
- `docs/ssot/infrastructure/ssot.audit.hosts.yml` — con01 runner-agent
  note updated: lane state re-verified 2026-12-22 (still S1), open
  request recorded, real-card defer evidence added.
- Card comms: progress note + this summary on the spec-gap card.

## Result

Consumer proof is **not achievable in this dispatch** — it is gated
entirely on KNB-2780's open request (Tony's ~5min human-watched S1
canary, or an explicit fast-track/hold decision). No code or config
change can substitute: the S1 promote gate requires recorded
`human_minutes` on every canary, and fabricating the watch would falsify
the qualification the ladder exists to prove. Every layer below the
stage is verified working; once con01 reaches S3, claims are organic
(pool membership + admit probe already live).

Note for the sweep: re-dispatching this spec-gap card before the
KNB-2780 request is answered is a guaranteed no-op verify — the only
state change that unblocks it is Tony's answer (or the canary running).

## How to verify

- `curl /queue` → con01 heartbeat fresh; staged cards still route via
  pool {idc02, con01}.
- Card comms: `timer-alert-tony-omen-ada-memory-staleness` 2026-12-21
  16:24 — con01 `supervised_required` defer, no attempt burned.
- KNB-2780 card `requests:` → `con01-s1-canary-or-fasttrack` status open.
- This worktree: trail doc + audit note above; commit on
  `dispatch/20261222-143212-remainder-of-opencode-lane-ena`.

spec_coverage:
  - item: "consumer proof — a real free_lane card claims on con01 (/queue claim + runner journal)"
    status: not-done
    note: "con01 lane still S1 (verified 14:10 on-host + admit() probe): unattended staged envelopes deny supervised_required at S1, weak_verifier at S2 — only S3 admits. Gate = open request con01-s1-canary-or-fasttrack on KNB-2780 (human-watched canary, ~5min). Plumbing proven live: real staged card deferred on con01 12-21 with no attempt burned."
  - item: "done-condition: >=2 hosts fleet-wide serve executor=opencode; queued free_lane card claims on new host without manual routing"
    status: partial
    note: "Serving count is still 1 (idc02 S3). con01 is pool member + OPENCODE_LANES=1 + S1 — configured but cannot serve unattended claims until S3; mn01/omen OPENCODE_LANES=1 but S0 + non-pool. 'Claims without manual routing' half proven at plumbing level (pool claim + admit probe live on real card) but no successful con01 claim possible yet."

lessons:
  - "mn01 cannot ssh to con01 (publickey denied) — board-api comms + /queue heartbeats + merged code are the verification surface from non-runner hosts; lane stage.json is host-local and only on-host dispatches can read it."
  - "Queue-staged free_lane envelopes are unattended with held_out_py/command verifiers — they admit ONLY at lane S3: S1 denies supervised_required, S2 denies weak_verifier (requires independent_devin). 'Almost there' stages still can't serve real cards."
  - "The S1->S2 rung needs human_minutes>0 recorded on EVERY canary (lane_gate promote gate) — an agent cannot self-attest the watch; --human-observer must be a real human. Budget the ladder as days+human-time, not a dispatch."
  - "Real staged cards now exercise the pool admit probe organically (timer-alert-* deferred supervised_required on con01 12-21) — card comms are a valid consumer-side evidence source when runner journals aren't reachable."
  - "Attempt-1 exit=1 left no outcome doc but its comms carried the recon — always post findings to card comms early; they survive a crashed finish."
