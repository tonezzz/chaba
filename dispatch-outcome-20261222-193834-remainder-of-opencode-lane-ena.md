# Dispatch outcome — 2026-12-22-193834-remainder-of-opencode-lane-ena

Card: `opencode-lane-enable-opencode-lanes-1-on-16be2f-spec-gap`
(remainder of `opencode-lane-enable-opencode-lanes-1-on-16be2f` /
KNB-2727; lane program parent KNB-2780). Fifth dispatch on the same
two uncovered items; ran on mn01 but reached con01 via the
mn01→idc02→con01 ssh path — the deepest live verification any pass
has done. Prior failure note (attempt @14:05 on con01, exit=1 after
2.5min) was a transient unit exit; attempts 2-4 all completed and
merged cleanly.

## What was done

1. **Re-verified live state on both lane hosts.**
   - con01 (via idc02 jump): `stage.json` = **S1**,
     `jobs_completed {S0:6}` — unchanged since 12-20; the watched
     canary has NOT run. runner-agent env carries
     `OPENCODE_LANES=1`+`OPENCODE_BIN`+`JEV_LANE=1`;
     opencode-models-sync `Result=success`; opencode.json litellm
     provider has 24 enabled models incl. `agent-local` and
     `gemini-3.5-flash-lite`; `litellm-chaba.env` present (no
     per-alias keys file → launch falls back cleanly).
   - idc02: `stage.json` = **S3** (`{S0:5,S1:1,S2:5,S3:5}`),
     `OPENCODE_LANES=1` — sole pool member serving unattended
     staged claims; currently load-gated (5m load/core 3.94 > 1.5).
   - `/queue`: `devin-lane-rate-limit-governance` still held
     everywhere (executor=opencode, no envelope — the known
     declared-executor staging skip); `opencode-pilot-20261220-*`
     pinned `target_host=idc02`, blocked by idc02 load — no queued
     card could claim on con01.

2. **Re-confirmed the admit() gate chain in code.** con01 S1 denies
   every unattended envelope `supervised_required` (transient →
   deferred, no attempt); S2 would deny `weak_verifier`; staged
   dispatch refuses `unattended:false` outright
   (`runner-agent.py` ~4277) — only **S3** admits queue-staged
   claims. The S1→S2 rung requires `human_minutes` from a
   `--supervised --human-observer` run — cannot be self-attested.

3. **Staged the missing consumer-proof vehicle — OPS-3061**
   `opencode-lane-con01-consumer-proof` via `POST /card`
   (auto-armed, OPS-2688). Deliberately declared `lane:free_lane`,
   `target_host:con01`, `agent_profile:ops-readonly`,
   `model:litellm/gemini-3.5-flash-lite`, `llm_key_alias:chaba`
   with **no executor/lane_envelope** so queue-time staging
   (`_lane_envelope_plan`) generated the contract: stage floor S1,
   task_class=report, held_out_py verifier, heartbeat required
   (satisfied by `--controller-heartbeat` at launch).

4. **Live-verified the claim path against the new card.** `/queue`
   ~19:50: every non-con01 host blocks `target_host con01`; **con01
   itself defers** `"staged lane_envelope cannot be admitted …
   (supervised_required) — the card stays queued until the lane
   stage/quota admits it (promotion or requalification); no attempt
   burned"`. The claim-time admit probe is live on con01 for this
   exact card — when `stage.json` flips to S3 it claims on the next
   60s runner scan with zero further routing, producing the
   `/queue` claim + runner journal + verified artifact that IS the
   consumer proof.

5. **Declare-verify symmetry:** con01 runner-agent note in
   `ssot.audit.hosts.yml` amended with the OPS-3061 vehicle; trail
   doc `docs/ssot/jobs/ops/2026-12-22-opencode-lane-spec-gap-r4-con01-proof-vehicle.yml`;
   visibility comms on KNB-2780 (the card holding the open request).

## Deliverables (this worktree)

- `docs/ssot/jobs/ops/2026-12-22-opencode-lane-spec-gap-r4-con01-proof-vehicle.yml`
- `docs/ssot/infrastructure/ssot.audit.hosts.yml` — con01 lane note + OPS-3061
- Board: OPS-3061 created+queued with staged envelope; comms on this
  card and KNB-2780.

## Result

Both spec items remain **not-done** — no claim has fired (con01 is
still S1). The single blocker is unchanged and human: ONE ~5min
watched canary on con01
(`evals/opencode-lane/jobs/s1-opsread-con01-20261220.yaml`;
`lane_gate.py heartbeat` + `opencode_profiles.py run --supervised
--human-observer tony`). Open requests: `con01-s1-canary-or-fasttrack`
on KNB-2780 (since 14:11) and
`both-uncovered-spec-items-con01-consumer-1599b5` on the -spe card
(since 16:16). This is the fifth dispatch verifying the same gate.

What is NEW vs every prior pass: the automation gap is closed.
Before this dispatch no queued card could claim on con01 at S3 —
the pilots are pinned `target_host=idc02` and the governance card
has no envelope. OPS-3061 is now queued, correctly staged, and
already visible in con01's live admit probe; the canary→S2→S3 chain
now ends in an automatic, verifiable claim with no further dispatch
required.

## How to verify

- `curl /queue` → `opencode-lane-con01-consumer-proof` (OPS-3061):
  non-con01 hosts `target_host con01`; con01
  `supervised_required … no attempt burned`.
- Card OPS-3061 `action.lane_envelope` — staged by queue-time
  `_lane_envelope_plan` (comms line on the card).
- con01 `~/.local/state/opencode-lane/stage.json` = S1 (via
  `ssh idc02 'ssh con01 …'` — mn01 has no direct con01 ssh).
- KNB-2780 card `requests:` → `con01-s1-canary-or-fasttrack` open.
- Trail: `docs/ssot/jobs/ops/2026-12-22-opencode-lane-spec-gap-r4-con01-proof-vehicle.yml`.

spec_coverage:
  - item: "consumer proof — a real free_lane card claims on con01 (/queue claim + runner journal)"
    status: not-done
    note: "con01 lane still S1 (verified live ~19:45 via idc02 jump): unattended staged envelopes deny supervised_required; staged dispatch refuses unattended:false — only S3 admits. Gate = Tony's ~5min watched canary (open request con01-s1-canary-or-fasttrack on KNB-2780). NEW: OPS-3061 now queued+pinned con01 with staged envelope — con01's live admit probe already defers it correctly; it auto-claims the scan after S3 promotion, producing the /queue claim + journal evidence with no further routing."
  - item: "done-condition: >=2 hosts fleet-wide serve executor=opencode; queued free_lane card claims on new host without manual routing"
    status: not-done
    note: "Serving count is 1, not >=2: idc02 S3 (quota-fixed, currently load-gated), con01 S1 supervised-only, mn01/omen/dell OPENCODE_LANES=1 but S0+non-pool. 'Claims without manual routing' now has a live vehicle: OPS-3061 queued free_lane card claims on con01 automatically once S3 lands — pending only the human canary chain on KNB-2780."

lessons:
  - "mn01 has no direct con01 ssh but CAN reach it via `ssh idc02 'ssh con01 …'` — the two-hop path works for live stage.json/unit checks when a dispatch lands on mn01."
  - "Queue-time lane_envelope staging (_lane_envelope_plan) fires at card CREATE when the card is specced+auto-armed: declare lane/target_host/agent_profile/model/llm_key_alias but NEVER executor or lane_envelope — the planner generates stage floor (profile min=S1), task_class, artifact, verifier consistently."
  - "A target_host pin to a pool member narrows claims to that host while the envelope still pool-rebinds — the clean way to guarantee a specific host wins a staged claim for consumer proof."
  - "action.task_class must NOT be predeclared without executor=opencode — do_create rejects bare task_class outside KK_MAC/CLAUDE class sets; leave it unset and let staging default it (report for ops-readonly)."
  - "Fifth consecutive gated verify on this card — the remaining chain (canary→S2→S3→OPS-3061 auto-claim) needs only Tony's ~5min watch; further auto re-dispatches before KNB-2780 moves are guaranteed no-ops."
