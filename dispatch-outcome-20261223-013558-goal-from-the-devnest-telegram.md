# Dispatch outcome — tg-relay-dispatch-command (OPS-3009)

## What changed

Tony can now queue a kanban card for dispatch straight from the DevNest
Telegram group: `RUN OPS-3000`, `QUEUE <ref>`, or `DISPATCH <ref>` (all
canonicalize to `run`). The relay resolves the card, gates on the same
approver allowlist as APPROVE/REJECT, refuses cards already
queued/running with their live state (never re-queues), then POSTs
`/action {id, do:"queue", from:"tony", host?}` to board-api and replies
`RUN OPS-0905: queued — kanban-dispatch picks up within ~2 min; watch
comms`. `host=<h>` pins `action.host` at queue time (e.g.
`RUN OPS-3000 host=tony-omen`); `repo=` and other overrides are refused.

Because `/action` answers soft-refusals (attempt cap, human lane) with
HTTP 200 + a reason string, the relay re-reads `GET /card/<id>` after the
POST and only claims success when `action.status` actually landed
(queued/running/starting/claimed) — otherwise it reports the refusal.
Every attempt, success or refusal, is audited to
`STATE_DIR/audit.jsonl` like the existing commands.

### Stretch items — both done

- `KILL <ref>` / `CANCEL <ref>` → `/action do=hold` with
  `reason:"kill via devnest-tg"`. Approver-gated, explicit ref only, no
  overrides. Pre-checks refuse live claims (running/starting/claimed),
  done cards, and already-idle backlog cards with a state reply; the
  post-POST re-read verifies `action.status=idle` before claiming
  "back to backlog".
- `dispatches` (bare) → read-only list of queued/running/starting/
  claimed/held cards with runner, host pin, and attempt count. No
  approver gate — same visibility as explain/status.

## Files

- `scripts/devnest/devnest-tg-relay.py` — `run|queue|dispatch|kill|
  cancel|dispatches` verbs in `COMMAND_RE`/`BARE_VERB_RE`,
  `_VERB_ALIASES` (queue/dispatch→run, cancel→kill),
  `parse_run_operand()` (minimal `host=` override grammar), run +
  kill + dispatches handler branches, docstring command list.
- `scripts/board/board-api.py` — `do_action()` gained `host=` and
  `reason=` params; `/action` validates `host` for `do=queue`
  (`dr.HOST_ID_RE`), stamps `action.host` + a separate "host pin" comms
  line (the "queued for processing" text is exact-matched by
  RETRY_REARM/REARM re-arm lists — deliberately untouched), re-pins on
  already-queued cards, carries both fields through `_verify` →
  `_reapply_action()` so proven-lost writes re-apply intact;
  `do=hold` appends `reason` to its "put on hold" comms line.
- `tests/test_devnest_tg_relay.py` — +11 tests: parse aliases,
  operand overrides, queue success/host pin, non-approver/unknown/
  already-running/already-queued/unsupported-override/bare-verb/
  soft-refusal paths, kill hold+reason+alias+refusals, dispatches list.
- `tests/board/test_board_api_action_persistence.py` — +2 tests:
  queue+host pin saved, bad host → 400, re-pin on already-queued,
  verify re-apply carrying host; hold+reason saved, verify re-apply
  carrying reason.

## Result / verification

- `pytest tests/test_devnest_tg_relay.py` — 83 passed.
- `pytest tests/board/test_board_api_action_persistence.py
  tests/board/test_board_api_mutations.py` — 50 passed.
- `pytest tests/board/test_board_api_claim_gates.py test_archive.py
  test_queue_starvation.py test_lane_routing_consistency.py
  test_devin_lane_gate.py` — 132 passed.
- Full `tests/board` suite: 28 failures, all pre-existing/environmental
  (missing generated web assets, live fleet rate-limit state leaking
  into runner-agent tests) — none touch `do_action` or the relay.
- Merge gate (`dispatch_repos.REPO_TESTS` fixed file list) does not
  include the new test files; `test_board_api_mutations.py` (the only
  gate file near this change) passes.

## Deployment note (needs Tony)

The relay runs as the `devnest-tg-relay.service` user unit on idc03 —
a long-running process, so it needs a service restart after the merged
code reaches that host's exec checkout (`chaba-repo-sync` on idc03 is
15-min cadence). Per host-hygiene rules the restart needs Tony's
approval; nothing was deployed from this worktree.

spec_coverage:
  - item: "Add run|queue|dispatch verb(s) — one canonical, others aliased —
           to COMMAND_RE/BARE_VERB_RE + handler; 'RUN <ref>' with minimal
           overrides (host only)"
    status: done
    note: "run canonical; queue/dispatch alias via _VERB_ALIASES;
           parse_run_operand accepts only host=<h>, refuses repo= etc."
  - item: "Handler: resolve_card -> approver gate -> refuse
           unknown/ambiguous/already-queued-or-running with state ->
           POST /action do=queue host? -> confirmation naming card +
           expected next step"
    status: done
    note: "devnest-tg-relay.py run branch; re-reads /card/<id> post-POST
           so soft-refusals (attempt cap etc.) report honestly; reply
           names card + 'kanban-dispatch picks up within ~2 min'."
  - item: "Audit every attempt (success AND refusal) to
           STATE_DIR/audit.jsonl"
    status: done
    note: "all new branches route through the shared refuse()/_audit()
           path; result=queued|killed|listed|refused."
  - item: "Update module docstring command list"
    status: done
    note: "docstring lists RUN/KILL/dispatches + alias semantics."
  - item: "Tests: approver queues -> /action do=queue; non-approver
           refused; unknown ref refused; already-running state reply"
    status: done
    note: "tests/test_devnest_tg_relay.py RUN section, 11 tests green."
  - item: "STRETCH: KILL/CANCEL -> /action do=hold with reason"
    status: done
    note: "kill canonical, cancel alias; board-api do=hold accepts
           reason= appended to 'put on hold' comms; live-claim/done/
           idle-backlog pre-refusals."
  - item: "STRETCH: DISPATCHES bare command listing running/queued cards"
    status: done
    note: "read-only, ungated; lists queued/running/starting/claimed/
           held with runner + host pin + attempts."
  - item: "Constraints: worktree-only, no push/deploy; no new secrets,
           services, or Bot API methods"
    status: done
    note: "no commits/pushes made; only existing _board_get/_board_post
           + _send_text paths used; idc03 unit restart left for Tony."

lessons:
  - "/action do=queue soft-refusals answer HTTP 200 with a reason string —
    verify mutations by re-reading GET /card/<id>, never by trusting the
    POST body alone."
  - "board-api comms texts 'queued for processing'/'put on hold' are
    exact/substring-matched by runner re-arm logic — extend them by
    appending (or add a sibling field/line), never by rewriting."
  - "verify-or-loud (_verify/_reapply_action) replays do_action — any new
    do_action param must be threaded through the _verify payload or
    proven-lost writes re-apply without it."
  - "BARE_VERB_RE alternation needs the longer word first
    (dispatches|dispatch) when one is a prefix of the other."
