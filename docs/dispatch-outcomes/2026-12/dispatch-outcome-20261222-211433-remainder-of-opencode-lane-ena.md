# Dispatch outcome — 2026-12-22-211433-remainder-of-opencode-lane-ena

Card: `opencode-lane-enable-opencode-lanes-1-on-16be2f-spec-gap`
(remainder of `opencode-lane-enable-opencode-lanes-1-on-16be2f` /
KNB-2727; lane program parent KNB-2780). Sixth dispatch on the same
two uncovered items; ran on mn01, reached con01 via the
mn01→idc02→con01 ssh path. Prior failure note (14:05 con01 run,
exit=1) was transient; attempts 2-5 all merged cleanly.

## What was done

1. **Re-verified live state on both lane hosts + the queue.**
   - con01 (via idc02 jump, ~21:19): `stage.json` = **S1**,
     `jobs_completed {S0:6}` — unchanged since 2026-12-19; the
     watched canary has still never run. runner-agent env carries
     `JEV_LANE=1` + `OPENCODE_LANES=1` + `OPENCODE_BIN`. Host is
     currently load-gated too (load avg 43.5).
   - idc02 (~21:16): `stage.json` = **S3** (`{S0:5,S1:1,S2:5,S3:9}`),
     exec checkout runs lane_gate @ `a8fcfd65f1c` — the S3
     `quota: None` fix IS deployed, so idc02 serves uncapped again.
     `OPENCODE_LANES=1` live.
   - `/queue` 21:16: OPS-3061 (`opencode-lane-con01-consumer-proof`)
     still queued pos 6 — con01's live admit probe still defers it
     `supervised_required … no attempt burned`; `lane_stall.parked`
     did NOT remove it from scans, so it stays armed to auto-claim
     the first scan after S3. `opencode-pilot-20261220-ssot` now
     shows `retry cap (3 fails)` on idc02 (separate from quota).

2. **Re-confirmed the gate is hard, not policy.** `lane_gate.py`
   S1 `supervised:True` denies all unattended envelopes;
   `opencode_profiles.py` ~1459 hard-errors `--human-observer`
   unless `--supervised` AND interactive TTY — a headless dispatch
   cannot run the canary, period. S2 would still deny OPS-3061's
   `held_out_py` envelope (`weak_verifier`) — consumer proof truly
   needs S3.

3. **New finding — merge-sweep self-collision bug (filed OPS-3074).**
   `_maybe_card_spec_gap` builds `child=(cid+'-spec-gap')[:60]`; the
   `-spe` card id is exactly 60 chars → child==cid → POST /card with
   the parent's own id → board-api 400, and the `already exists`
   dedupe never matches because `api_post` surfaces
   `HTTPError: HTTP Error 400` (body lost). Result: retry+comms spam
   every sweep since 15:28. Also explains the -spe card's origin —
   it IS this card's truncated auto-carded remainder, a duplicate
   vehicle for the same two items. Filed
   `merge-sweep-spec-gap-60char-selfcollision-400-loop` (OPS-3074,
   queued) and posted a triage note on the -spe card recommending it
   be closed as covered-by-spec-gap.

4. **Declare-verify symmetry:** trail doc
   `docs/ssot/jobs/ops/2026-12-22-opencode-lane-spec-gap-r6-gate-recheck.yml`;
   progress + triage comms on this card and the -spe card.

## Deliverables (this worktree)

- `docs/ssot/jobs/ops/2026-12-22-opencode-lane-spec-gap-r6-gate-recheck.yml`
- Board: OPS-3074 filed (merge-sweep bug); comms on this card and
  `…-spec-gap-spe`.

## Result

Both spec items remain **not-done** — no claim has fired (con01 is
still S1). The single blocker is unchanged and human-only: ONE ~5min
watched canary on con01
(`evals/opencode-lane/jobs/s1-opsread-con01-20261220.yaml`;
`lane_gate.py heartbeat` + `opencode_profiles.py run --supervised
--human-observer tony`, commands on KNB-2780 request
`con01-s1-canary-or-fasttrack`, open since 14:11). After it:
S1→S2 promote → 5 prefilled `s2-pilot-*-con01.yaml` runs
(independent_devin finalize each) → S2→S3 → OPS-3061 auto-claims =
consumer proof + done-condition, all automatic from there.

Process note: this is the sixth consecutive dispatch verifying the
same gate — each re-dispatch burns a session for a guaranteed no-op
until KNB-2780's request is answered. Recommend Tony run the canary
or hold this card; the -spe duplicate can be closed.

## How to verify

- `curl /queue` → `opencode-lane-con01-consumer-proof`: non-con01
  hosts `target_host con01`; con01 `supervised_required … no
  attempt burned`.
- con01 `~/.local/state/opencode-lane/stage.json` = S1 (via
  `ssh idc02 'ssh con01 …'`).
- idc02 `stage.json` = S3, lane_gate @ a8fcfd65f1c deployed.
- KNB-2780 `requests:` → `con01-s1-canary-or-fasttrack` open.
- Trail: `docs/ssot/jobs/ops/2026-12-22-opencode-lane-spec-gap-r6-gate-recheck.yml`.

spec_coverage:
  - item: "consumer proof — a real free_lane card claims on con01 (/queue claim + runner journal)"
    status: not-done
    note: "con01 lane still S1 (verified live ~21:19 via idc02 jump): unattended staged envelopes deny supervised_required; --human-observer hard-requires interactive TTY so no dispatch can self-serve the canary. OPS-3061 remains queued+pinned con01 with staged envelope — con01's live admit probe still defers it correctly; it auto-claims the scan after S3 promotion. Sole blocker = Tony's ~5min watched canary (open request con01-s1-canary-or-fasttrack on KNB-2780)."
  - item: "done-condition: >=2 hosts fleet-wide serve executor=opencode; queued free_lane card claims on new host without manual routing"
    status: not-done
    note: "Serving count is 1, not >=2: idc02 S3 healthy again (quota fix a8fcfd65f1c deployed, jobs S3:9), con01 S1 supervised-only, mn01/omen OPENCODE_LANES=1 but S0+non-pool. 'Claims without manual routing' vehicle armed: OPS-3061 queued free_lane card auto-claims on con01 once S3 lands — pending only the human canary chain on KNB-2780."

lessons:
  - "merge-sweep _maybe_card_spec_gap child=(cid+'-spec-gap')[:60] self-collides when cid is already 60 chars — and the 'already exists' dedupe misses because api_post stringifies HTTPError without the response body; any >=55-char card id can trigger an infinite 400 retry loop (OPS-3074 filed)."
  - "A truncated spec-gap child id can look like a normal suffix ('-spec-gap-spe') — check id length before assuming card provenance; the -spe card was this card's own auto-carded remainder."
  - "lane_stall.parked=true does NOT remove a queued card from claim scans — /queue still shows per-host admit verdicts; parked is a triage flag, not a scan exclusion."
  - "idc02's S3 quota fix (a8fcfd65f1c, quota None) is live in its exec checkout — serving capacity restored; remaining fleet gap is purely con01's S1->S3 ladder."
  - "Six consecutive gated verifies on this card — the only unblock is Tony's interactive-TTY canary; consider holding the card to stop re-dispatch burn until KNB-2780 moves."
