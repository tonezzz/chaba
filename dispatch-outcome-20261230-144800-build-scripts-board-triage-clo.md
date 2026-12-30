# Dispatch outcome — triage-close-candidate-report

Card: `triage-close-candidate-report` (KNB-3613)
Host: idc02 · branch: `dispatch/20261230-144800-build-scripts-board-triage-clo`

## What changed

- `scripts/board/triage_close_candidates.py` — rewrote the 95-line stub
  (added earlier in 86c4013) into the full spec'd tool (~590 lines).
  Read-only: the only board calls are `board-cli get` (GET /cards); it
  never POSTs and never mutates a card.
- `docs/kb/board-triage-close-candidates.md` — usage, heuristic
  reference, and report-only scheduling examples (systemd timer/cron
  snippets, not installed).

## How it works

- **Input**: default runs `board-cli get --column <col> --limit N`
  itself (board-cli's `get` has no `--json` flag — its output is JSON;
  noted in --help). `--column any|all` merges all five board columns.
  `--input FILE` / `--stdin` score a saved dump instead of fetching.
- **Comms classifier**: each comm is classed noise → blocker → info →
  positive → neutral. Noise covers creation-time `possible
  duplicate/overlap` hints, `card stamped:`/`schema:`/`spec-refs`, host
  `defers:` lines, pub-* notices, CI-failure mail, lifecycle
  started/claimed/finished(ok). Blocker covers reopen/moved-done->
  backlog, still-suspicious, needs-*, failed/exit=1, pending owner
  decision, "Next:"/keep-open/remaining/follow-up/phase-N. Info covers
  analysis comms (Overlap check, QUOTA, CATALOG, Design input, wave-N)
  that can be blockers but never evidence.
- **Chronology**: the last positive comm only scores when no blocker
  comm follows it; a reopen after close evidence is a -10 owner
  override. Trailing noise/neutral/info after the deliverable earns the
  "CI/mail noise after deliverable" bonus.
- **Tracker/spec-gap lookups**: duplicate/rollout/superseded comms are
  regex-extracted and verified against the board via lazy per-id
  `board-cli get <id>` reads (cached, capped by `--max-lookups`,
  default 80 — narrow reads per board-api-read-door.md). `*-spec-gap`
  cards probe for a newer `-spec-gap` gen and a closed parent/base.
- **Negative filters**: active `action.status` (queued/running/…)
  excludes the card outright; open `requests[]`/`ask` (-4),
  `awaiting_action` (-3), `action.status=failed`/result/last_failure
  penalties, `action.verified=false` (-1).
- **Output**: markdown table `| id | title | score | signals | evidence
  | proposed close |` where proposed close is
  `python3 scripts/board/board-cli.py action <id> close`; `--json` /
  `--json-out` emit the same rows as JSON; `--out` writes the report
  file; `--show-all` includes scored non-candidates (excluded rows are
  marked `EXCLUDED (<reason>)`).

## Verification (live on idc02, 2026-12-30 ~15:02 +0700)

- `python3 scripts/board/triage_close_candidates.py --column backlog`
  → scored 239 cards, **3 candidates**, 33 lazy lookups, ~60s.
  Candidates: `set-sector-laggard-catchup-study` (score 4 — CLOSE-OUT
  comm, artifacts landed, falsification record),
  `bench-triage-live-corpus-safe-close` (3 — implemented on PR #554),
  `idc03-ada-voice-push-cred-gap` (3 — FIXED comm). Each row carries
  signal names + evidence comm text + proposed close command.
- `--column any` → 331 non-done cards scored; review-column
  spec-gap/done-status cards surface correctly (e.g.
  `tg-report-system-consolidation` review, score 5).
- Negative paths verified: all 37 `status=done` backlog timer-alerts
  score -6..-8 (reopened by Tony after close — correctly rejected);
  queued spec-gap remainders are excluded as active; cards with open
  requests/awaiting_action score negative; `finished (failed)` comms
  classify as blockers.
- `--input`/`--stdin`/`--out`/`--json-out`/`--show-all`/`--help` all
  exercised; script runs from any cwd (BOARD_CLI resolved via
  `__file__`).

## Spec coverage

spec_coverage:
  - item: "Build scripts/board/triage_close_candidates.py (read-only)"
    status: done
    note: rewrote stub; only board-cli get calls, zero mutations
  - item: "Input: board-cli get --column backlog --json (or --column any)"
    status: done
    note: default fetch + --column any/all merge + --input/--stdin dump
      modes; board-cli get emits JSON natively (no --json flag exists)
  - item: "positive: action.status/result done|merged|verified|complete
      while backlog"
    status: done
    note: DONE_STATUSES +4, action.result ok/fail classes, verified ±
  - item: "positive: last comms delivered/merged/landed/implemented/
      fixed/all clear/no alert/fp=cleared/verified with no unresolved
      blocker after"
    status: done
    note: chronological classify; +3 only when no neg/reopen comm after
      last pos
  - item: "positive: rollout/duplicate points to active tracker"
    status: done
    note: DUP_RE + lazy board lookups; +3 active / +2 done / +1 other
  - item: "positive: spec-gap remainder superseded by newer gen/parent
      closed"
    status: done
    note: -spec-gap suffix probing; verified firing on live board
  - item: "positive: CI/mail noise after deliverable"
    status: done
    note: +1 when only noise/neutral/info comms follow last positive
  - item: "negative: queued/running/starting"
    status: done
    note: ACTIVE_STATUSES hard-exclude
  - item: "negative: recent failed without superseding fix"
    status: done
    note: status=failed -3, result fail -2, last_failure -2; a later
      positive comm supersedes via chronology
  - item: "negative: pending owner decision/human gate"
    status: done
    note: open requests -4, awaiting_action -3
  - item: "negative: explicit open next work"
    status: done
    note: next:/keep open/remaining/follow-up/phase N in NEG_RE
  - item: "Output: markdown table (id,title,score,signals,evidence,
      proposed close command) and JSON; never mutate cards"
    status: done
    note: both emitters verified live
  - item: "Add usage to docs/kb or script --help"
    status: done
    note: both — full epilog in --help + docs/kb page
  - item: "Done when: runs on idc02, produces candidate list with
      evidence, can be scheduled as report-only"
    status: done
    note: verified live on idc02; --out/--json-out + kb scheduling
      section (no unit installed — report-only capability, not a job
      card)

## Notes for reviewer

- The 3 backlog candidates are genuinely close-shaped but each still
  wants a human glance (e.g. `bench-triage-live-corpus-safe-close` says
  "implemented on PR #554" — PR merge state not verified by the
  script). That is the intended confirm-first design.
- `--min-score 2` surfaces `*-spec-gap` cards whose parent closed
  (score +2) — deliberately below the default threshold of 3 since a
  closed parent does not prove the remainder is covered.
- Follow-up idea (not carded — trivial): a `--since` mode or a
  board-api `/cards?fields=` projection could cut the primary fetch
  cost if the report ever runs frequently; current cost is one
  column-scoped call + ≤80 narrow lookups.

lessons:
  - "board-cli get has NO --json flag — output is always JSON; spec
    phrasing 'get --column X --json' means the JSON payload, not a flag"
  - "comms classifiers must check noise BEFORE pos: 'card stamped:
    spec_verified=…' contains 'verified' and would fake evidence"
  - "NEG/INFO regexes need re.I — 'Next:'/'Phase 3'/'HOLD' are
    capitalized in real comms; case-sensitive matching silently
    missed them"
  - "an informational comm ('Design input … PR #547 merged') can carry
    a pos keyword without being resolution evidence — separate INFO
    class between neg and pos"
  - "lazy per-id board-cli get <id> lookups (cached, capped) resolve
    cross-column tracker/spec-gap refs without violating the
    board-api read-door rule against whole-board dumps"
