---
name: card-ops-sweep
description: Use for status/process/continue requests involving one or more Kanban cards, DevNest runners, Jules sessions, or PR closeout.
---

# Card Operations Sweep

Follow `docs/kb/card-status-and-processing.md`. Use this skill to reconcile
the board, executor, and artifact without repeating full scans or status polls.

1. Extract the named cards and decision needed. Board reads have two fast
   paths — prefer them over `board-cli get` dumps (a full `/queue` fetch is
   ~800KB of JSON):
   - **ada-control MCP tools** (available in Devin sessions): `ada_card_pick`
     (strategy sweep|high-value|stale|queue — compact picks + selection
     tokens), `ada_kanban_sweep` (read-only stuck-work snapshot: queue
     counts, classified attention items, active work,
     `mutations_performed: []`), `ada_card_context` (one card's fields +
     requests + recent comms + referenced files), `ada_status`,
     `ada_next_card`, `ada_attention`. Verified live 2026-12-29.
   - **board-api HTTP doors**: `/board/sweep`, `/board/context`,
     `/board/pick` for the same data without MCP.
   When running under Ada-OCB, call `ada_kanban_sweep` first. Otherwise
   prefer these compact reads; never fetch the full board for a small,
   named set. Mutations still go through the gated paths below — the MCP
   `board.respond`/`board.card_action`/`board.envelope_stage` tools are
   confirmation-gated two-call writes designed for ada-ocb; for Devin,
   `board-cli.py`/`board-api` POSTs remain the write path.
2. Batch independent board reads. Read `comms` only for pending requests,
   failures, or state contradictions.
3. Reconcile remote work in one pass. List relevant executor sessions once;
   fetch activities only for `AWAITING_USER_FEEDBACK`, `COMPLETED`, or a
   board/session mismatch. Inspect a PR/checks only when linked to that work.
4. Reuse answers already in card requests/comms. Do not ask the same approval
   again or start a duplicate claim. While waiting, do only independent work.
5. Do not sleep-poll. Report the snapshot time, actual state, blocker, and
   next action. A status refresh needs a user request or new evidence.
6. Completion requires the declared artifact, passing relevant checks, and
   merged/verified state. A runner tombstone or a completed agent session
   alone is not completion.
7. Keep the response compact: one line per card with state, evidence, and
   blocker/next step. Separate Devin spend from provider quotas and local
   machine cost; do not run billable probes without authorization.

The procedure's authoritative read and cost details are in
`docs/kb/card-status-and-processing.md`.

## Queue planning for batch dispatches

When queueing or dispatching >=2 cards at once (batch queue, wave, sweep
close-out), plan the order before pushing — the goal is maximum parallel
safe work, not just a bigger queue. Proven pattern (2026-12-18):

1. **Extract the collision surface.** From each card's `spec:`/`action:`,
   list the files it will touch (paths, globs, generated files) and the
   hosts it targets (hostnames, units, services, inventory groups).
2. **Build the collision matrix.** Two cards collide when they touch the
   same file path (union-merge helps card YAML but not code), the same
   generated artifact, or the same host resource (unit, port, lockfile,
   shared inventory). Different trees/hosts = parallel-safe — EXCEPT for
   declared shared-resource surfaces (below): cards that merely share a
   build/publish/install pipeline collide even when their files and hosts
   differ.
3. **Sequence same-path cards.** Cards that must touch the same file or
   the same host state run one at a time: queue the second with a comms
   note `queue after <id> merges` so the dispatcher holds it until the
   first is merged/verified — or bundle them into one card/dispatch when
   the edits are tightly coupled.
4. **Parallel wave the rest.** Independent cards go out together; state
   the wave grouping in comms so the order is auditable.
5. **Recurrence-preventers first.** Cards that fix the mechanism that
   caused sibling failures (gates, hygiene, sync) go before the cards
   that work around it — otherwise the workaround work may be redone.
6. **Run trivial work inline.** A read-only investigation or one-command
   check (<~15 min, single host) is done in-session, not dispatched —
   dispatch overhead exceeds the work (reference: kk-mac-disk-91).

### Shared-resource surfaces (serialize across repos)

Some resources are single-writer regardless of which repo a card edits.
Cards on these surfaces serialize — never wave them together, even when
paths/hosts look disjoint:

- **chaba-phone build/publish/install** (card
  chaba-phone-parallel-session-collisions, incident 2026-12-24): parallel
  phone sessions collided on branch checkouts (push rejected — branch
  checked out in the dell copy), non-monotonic `versionCode`s (a vc70
  adb side-install made later channel publishes vc68/69 fail with
  `VERSION_DOWNGRADE`), and rebase races on the shared build checkout.
  `publish-apk.sh` now enforces channel monotonicity
  (`vc = max(gitCount, channelVc+1) + EXTRA_OFFSET`), but ordering is
  still the planner's job: any card whose spec mentions chaba-phone,
  APK publish, `adb install`, or version codes shares ONE serialization
  lane — queue `queue after <id> merges` between them. Decided
  convention (Tony, request card-ops-serialization-is-now-documented-
  f92396): per-session branches `phone/<card-id>`, publish only from
  the tony-dell sync point, and side-installs ONLY via chaba-phone
  `scripts/adb-install.sh` — it bumps the channel `floor.json` on
  idc03 so `publish-apk.sh` can never compute a versionCode below a
  device-installed build (patch:
  docs/reports/2027-01-01-chaba-phone-parallel-collisions-floor.patch,
  applied to chaba-phone main as 61ae3c5 on 2027-01-02).

Mark the intended order on each card via comms (`wave N`, `queue after
<id> merges`, `inline`) — the board, not the dispatcher's memory, is the
source of truth for sequencing.
