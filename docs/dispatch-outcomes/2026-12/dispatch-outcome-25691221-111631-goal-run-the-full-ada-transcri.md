# Dispatch outcome — ada-transcript-audit fd451a1e53

Card: `ops-ada-transcript-audit-fd451a1e53-20261221` (ADA-2905). No repo commit needed — audit/report only; closed with `no-op:` on card comms.

## What was found

- **Host correction:** the card said SSH to idc01, but idc01 is offline on Tailscale (~60d). The live `ada-ha-tony` transcript corpus and user journal are on **idc03** (`~/.local/share/ada/transcripts/2026-*.md`, `journalctl --user -u ada-ha-tony`). Audited 14 transcripts newer than the tony-dell marker `2026-12-06T11:09:12Z`.
- **fd451a1e53 (target):** 2026-12-21 10:47–10:56 ICT on idc03, Gemini Live `gemini-3.1-flash-live-preview`, client `user-tony-phone`. All function calls were `ok:True` (`kanban` list/next/read, `set_facial_expression` x2); no `ok:false`, top-level error, `err` payload, `needs_confirm`, arg-shape anomaly, or `delivered:0`. Two provider stream drops (10:53:31, 10:55:38, code 1008 inactivity) reconnected; provider `assistant response completed duration_ms` exceeded 8s eight times, worst 14.3s after the second reconnect.
- **Phantom root cause:** both 10:48:58 and 10:49:42 `phantom_write_claim` + `phantom_claim_revoice` events were **pure model omission** — Ada narrated write/dispatch intent (`ssot.jobs.yml` path update / send Devin) with no `function_call` in the turn and no preceding failed/timed-out tool call. MDDB `ada-ha-events-tony` ops-event texts match the transcript claims exactly. After the forced revoice she repeated the claim pattern 5+ more times. Existing card `ada-voice-phantom-write-claim-thai-dispatch-20261221` (DEV-2906, doing) covers the fix.
- **ssot.jobs.yml/idc02 fix:** already carded as `fix-models-sync-route-truth-idc02` (backlog; comms say resolved end-to-end 2026-12-19). The exact ask was to change the opencode-models-sync `--from-config` path from `stacks/idc03/litellm/config.yaml` to `stacks/idc02/litellm/config.yaml` in `docs/ssot/infrastructure/ssot.jobs.yml`, update Route-truth notes, audit other stale idc03 litellm refs, re-render/converge, and verify green. This worktree's `ssot.jobs.yml` already shows every opencode-models-sync exec on `stacks/idc02/litellm/config.yaml` — no duplicate card filed.
- **Window-wide:** 28 findings across 14 sessions — 6 fail, 3 phantom, 2 usage, 1 degraded, 4 teardown/NO_RESULT, 12 latency>8s. Notable: `ada_market_quote kind=gold` returned `ok:false error:'None'` x3 on 2026-12-20 (filed triage card `audit-fail-ada-market-quote` = ADA-2907, backlog/unarmed, spec_verified stamped); `ada_memory_search` 8s timeouts/CircuitOpen (covered by `ada-memory-search-cms-plane-circuit-breaker`); `control_entity light.lamp` ghost entity (tool returned close_matches); context_rotate x3, dead_turn/language_drift on 1829fda323, leak_detected spoken tool call on ea549039e5.
- **Marker:** `~/.local/share/devin/ada-audit-marker` updated to `2026-12-21T04:22:40Z`.

## Result / deliverables

- Structured per-session audit report + `no-op:` close posted to card comms on board-api.
- New card filed: `audit-fail-ada-market-quote` (ADA-2907) for `ada_market_quote` `error:'None'`.
- Verification: `cat ~/.local/share/devin/ada-audit-marker` → `2026-12-21T04:22:40Z`; card comms tail on `ops-ada-transcript-audit-fd451a1e53-20261221`; `GET /card/audit-fail-ada-market-quote`; `grep opencode-models-sync docs/ssot/infrastructure/ssot.jobs.yml` shows `stacks/idc02/litellm/config.yaml`.

spec_coverage:
  - item: "1. SSH to idc01, list ~/.local/share/ada/transcripts/2026-*.md newer than marker (include fd451a1e53)"
    status: done
    note: "idc01 verified offline (~60d Tailscale); live corpus is on idc03 — enumerated 14 transcripts newer than marker including fd451a1e53."
  - item: "2. Read the full transcript(s) — every user->Ada turn"
    status: done
    note: "All 14 in-window transcripts read; fd451a1e53 read in full (27 turns)."
  - item: "3. Pull every function_call (received|result) for session=fd451a1e53 from journalctl --user -u ada-ha-tony"
    status: done
    note: "Pulled from idc03 ada-ha-tony journal (host correction); all fd451a1e53 function_call received/result pairs captured — kanban x3 + set_facial_expression x2, all ok."
  - item: "4. Flag every ok:False, top-level error, err payload, needs_confirm round-trip, arg-shape anomaly, delivered:0, and turn latency >8s"
    status: done
    note: "fd451a1e53 had none of the error classes; latency>8s flagged (transcript-gap 11s + eight provider duration_ms>8s). Window-wide flags enumerated in card report."
  - item: "5. Explain why both 10:48:58 and 10:49:42 phantom_write_claim / phantom_claim_revoice events fired"
    status: done
    note: "Pure model omission — no backing/failed/timed-out tool call; ops-event texts match transcript; repeats continued after forced revoice."
  - item: "6. Extract the exact ssot.jobs.yml / idc02 path fix Tony asked Ada to make and file+queue a follow-up card via board-api if not already carded"
    status: done
    note: "Already carded as fix-models-sync-route-truth-idc02 and idc02 path verified present in this worktree's ssot.jobs.yml; no duplicate filed."
  - item: "7. Update ~/.local/share/devin/ada-audit-marker and post the structured per-session audit report in card comms; close no-op if no repo commit needed"
    status: done
    note: "Marker=2026-12-21T04:22:40Z; full report + no-op line posted to card comms; no repo commit required."

lessons:
  - idc01 is offline; Ada transcripts/journal live on idc03 — verify the real host before following stale card host pins.
  - tony-dell `~/.local/share/devin/ada-audit-marker` was ~15d stale; session-audit automation runs as `session-audit.service` on tony-omen (timer-alert card open/reopened) and idc03 only has `ada-transcript-archive.timer`.
  - idc03 `ada-ha-tony` user journal starts 2026-12-18; older transcript phantom/claim checks are transcript-inferred only.
  - `ada_market_quote kind=gold` fails with `ok:false error:'None'` (ADA-2907); degraded `web_search` fallback can still let Ada speak a price — check grounding before trusting the answer.
  - fd451 phantom_write_claim was pure model omission; forced revoice does not stop repeats — needs a tool-gated write path (DEV-2906).
