# Lane stall sweep + classifier-manual escape

Card `ops-dispatch-lane-health` (2026-12-19), evidence OPS-0138 /
OPS-0133. Lives in `scripts/board/kanban-dispatch.py`; shared envelope
helpers in `scripts/board/dispatch_repos.py`.

## The two stall classes

- **OPS-0138 — staged envelope unserved.** A queue-time
  `action.lane_envelope` (executor=opencode, target_host=idc02) sat
  `queued` ~1h unclaimed because no opencode runner served that host.
  Fixed by hand with `/card-set executor=devin`, which drops the stale
  envelope (`dr.drop_stale_lane_envelope`, OPS-2612 semantics).
- **OPS-0133 — classifier-manual invisible.** A `queue=true` create that
  classified `manual` lands `action.status=idle` + `lane=manual` —
  outside `load_dispatch_cards`' tracked set, so nothing ever queued it
  until a human noticed.

## What the sweep does (every kanban-dispatch tick)

Phase A (under the card flock, cheap mutations only):

1. `lane_stall_check` — for each `queued` card with a
   `lane_envelope`: if `action.queued_at` age > `KANBAN_LANE_STALL_MIN`
   (default 30m, `0` disables), post a `lane stall: envelope X unserved`
   comm, then — **only** when the envelope is queue-staged classifier
   output (`dr.lane_envelope_queue_staged`: free_lane + dispatch +
   opencode/idc02 signature) — drop the envelope and pin
   `executor=devin`, exactly the `/card-set` end-state. Paid-frontier,
   author envelopes, exotic profiles, and opencode-namespace model pins
   park `awaiting_action` instead of being voided. A second stall on
   the fallback route also parks — once per `queued_at` epoch
   (`action.lane_stall.qts`), so a re-queue re-arms.
2. Attempt-cap and `runner`-claimed cards are untouched; `_refuse_
   human_queue` classes can't reach the fallback (signature requires
   `lane=free_lane`, `type=dispatch`).

Phase B (lock released, network):

3. `_idle_manual_candidates` + `auto_queue_fire` — idle+manual+
   `lane_source` cards whose `classified as manual` comms is still the
   newest lifecycle event get ONE `POST /action do=queue` after
   `KANBAN_MANUAL_QUEUE_MIN` (default 15m, `0` disables), bounded by
   `KANBAN_AUTO_QUEUE_MAX` (default 1) durable `lane-health auto
   do=queue` marker comms. Board-api re-classifies under its own flock;
   all refusals still apply. Transport errors and `already *` races
   don't burn the shot.

## Operator notes

- The fallback is **once per queue epoch** — it repairs routing, it
  never claims. Claims still flow through the normal host-cap/budget
  gates.
- A parked card stays claimable; `/action do=retry` re-arms the sweep,
  `/card-set` re-routes manually.
- Kill switches: `KANBAN_LANE_STALL_MIN=0`, `KANBAN_MANUAL_QUEUE_MIN=0`.
