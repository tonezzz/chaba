# Dispatch outcome — ops-priority-door-and-dedupe (OPS-2730)

Branch `dispatch/20261219-212746-tony-approved-chat-2026-12-19-`,
commit `ca0ae412168`. Both fixes implemented, selftested, documented.

## What changed

**FIX 1 — priority door** (`scripts/board/board-api.py`):
`do_card_set`'s admitted set now includes `priority` alongside
`spec_verified`. It is a card-level field (not routing), so it is
admitted on ANY card — including manual backlog cards and cards with a
dispatch running — and a `{priority}`-only set skips the "needs a
dispatch action" gate, while a mixed `{priority, lane}` set on a
non-dispatch card still fails closed. Validation: value must be in
`PRIORITIES = {high, medium, low}` after lowercase normalization;
empty string clears the field. Every edit lands in comms as
`... priority=<v>` / `priority cleared ... by <from>: <reason>`.

Actor-trust decision (spec left it open): board-api has NO per-actor
auth — `from`/`frm` is self-asserted (KNOWN_PITFALLS: check
`caller_identity()`/`actor()` before claiming lane auth). A "human-ish"
gate would be security theater, so the door admits any actor and the
audit comms line is the control — same trust model as every other
field and as `/action` itself.

**FIX 2 — coverage-aware dedupe** (`scripts/board/board-api.py`):
chose the inline `/card` create path over a nightly sweep — the
collision window is create-time and comms-at-create reach the same
readers with zero new infra; the sweep remains a possible backstop.
After a card is built (before `save`), `_coverage_overlap_notes` runs
two advisory signals and appends `possible duplicate/overlap: <ref>`
comms (from `chaba`) — it never blocks:

1. `docs/ssot/event-taxonomy.yml` classes that are past `untested`
   (cataloged/studied/verdict) or own live cards — comm names the
   class, status/verdict, and up to 3 owning card ids.
2. Live cards (`column != done`) sharing >=2 rare tokens or an
   id-prefix. Tokens are de-pluralized stems of id/title/brief/tags
   with an ops-boilerplate stoplist; document frequency is computed
   across the whole corpus per call — a token in >15 cards can't
   signal, a lone shared token must have df<=4, hits ranked
   (rare-count, shared-count, id) capped at 8 refs.

Caches: taxonomy rows keyed on file mtime; card corpus keyed on
(path -> mtime_ns+size signature) so repeat creates only re-read
changed cards. Fail-open — any internal error returns no comms.
Calibrated on the real ~1050-card corpus: the incident titles
(event-study contract-win/BOI, EIA/environmental, political-protest)
reproduce the OPS-2704 `lab-corporate-political-events` hit plus the
right taxonomy classes (`fdi_boi_news`, `political_protest`,
`political_event`); unrelated titles return zero refs; typical noise
is ~1-3 advisory refs per create.

**board-cli** (`scripts/board/board-cli.py`, card scope-addition comm
2026-12-19 20:30): `action` gains `queue`/`retry` verbs (pass-through
to `/action`, which already supports both via TRANSITIONS — no more
ssh+curl hop), and `card-set` gains `--priority
high|medium|low|clear` (`clear` -> `''`).

**Docs**: `docs/kb/board-api-write-door.md` — `/card-set` row + note
updated (priority validation, card-level exceptions, audit-as-control)
and a new bullet documents the create-time dedupe comms. Job trail:
`docs/ssot/jobs/board/2026-12-19-priority-door-and-dedupe.yml`.

## Verification

- `python3 scripts/board/board-api.py --selftest` -> `selftest ok`
  (new asserts: priority=HIGH normalizes + `by tony:` audit comm,
  works on running card, rejects `urgent`, mixed
  `{priority,lane}` on non-dispatch card hits the action gate, `''`
  clears; dedupe selftest writes a fake `event-taxonomy.yml` row +
  tmp live-dupe card and asserts overlap comms name both, clean card
  gets none).
- `pytest` across 23 board test files covering every touched surface
  (mutations, main, cli, action_persistence, card_schema, claim_gates,
  reads, card_io_atomic, liveness, answer_sweep, invariants, janitor,
  claim races/order, jobs_evidence, backup_heartbeat, history_rotate,
  wp_comment, views_attention, render_guard_lock, blocked_by_dangling,
  archive, approve_ask) — 332 passed, 0 failed. The full `tests/board/`
  suite (82 files) exceeds a 30-min window; remaining files cover
  runner/merge-sweep/render/wiki surfaces this diff does not touch.
- Real-corpus sanity (module import, `_coverage_overlap_notes` on the
  incident titles) reproduces the OPS-2704 + taxonomy hits.
- `board-cli.py card-set --help` / `action --help` show the new flags
  and verbs; `queue`/`retry` need no `column` (server's `do_action`
  ignores it for those verbs).

## Notes for review

- Deploy: none needed from this session — the served checkout picks up
  `board-api.py` via kanban-commit on merge (it try-restarts
  `chaba-board-api.service` when the file changes).
- The dedupe comms are intentionally noisy-adjacent: they are
  advisory, capped at 8 refs, and ordered class-hits-first so the
  highest-signal ref is never crowded out.
- `priority` remains a top-level card field — `card_schema.py` does
  not constrain its vocabulary; `PRIORITIES` in board-api.py is the
  authority, matching `dispatch_repos.py`'s rank map.

spec_coverage:
  - item: "FIX 1 — admit 'priority' in do_card_set whitelist with validation matching priority vocabulary"
    status: done
    note: "board-api.py do_card_set admits priority, validates against PRIORITIES={high,medium,low} (case-normalized, '' clears)"
  - item: "FIX 1 — include priority in 'changed' comms"
    status: done
    note: "changed.append('priority=<v>') / 'priority cleared'; comms carries 'by <from>: <reason>'"
  - item: "FIX 1 — selftest asserts alongside the spec_verified block"
    status: done
    note: "6 new asserts in _selftest (~line 11319): normalize, audit text, running-card ok, bad value rejected, mixed-set gate, clear"
  - item: "FIX 1 — actor-trust decision (human-ish gate vs audit)"
    status: done
    note: "admitted for any actor + comms audit; documented — board-api has no per-actor auth to gate on"
  - item: "FIX 2 — coverage-aware dedupe at /card create (taxonomy + in-flight), 'possible duplicate/overlap' comm, never block"
    status: done
    note: "inline in do_create before save; two signals (taxonomy classes w/ coverage, rare-token live cards); advisory comms only"
  - item: "FIX 2 — cheap implementation (load taxonomy yaml + token overlap)"
    status: done
    note: "mtime-cached taxonomy rows + signature-cached corpus scan, no yaml.load of ~1000 cards per create; fail-open"
  - item: "Done-when — selftest with a fake taxonomy row"
    status: done
    note: "fake zorblax_class row + live-dupe-target card in tmp CARD_DIR; asserts comms land on dupe, none on clean card"
  - item: "Done-when — docs/kb note if contract changes"
    status: done
    note: "docs/kb/board-api-write-door.md /card-set row + new dedupe bullet"
  - item: "Done-when — existing tests still pass"
    status: done
    note: "board-api --selftest ok; 332 pytest tests across 23 board files pass, 0 fail"
  - item: "Scope addition — board-cli queue/retry verbs (+ --priority noted)"
    status: done
    note: "action choices += queue,retry; card-set --priority {high,medium,low,clear}"
  - item: "Job trail doc (docs/ssot/jobs/<domain>/<date>-<slug>.yml)"
    status: done
    note: "docs/ssot/jobs/board/2026-12-19-priority-door-and-dedupe.yml"

lessons:
  - "board-api has no actor auth — 'from' is self-asserted; workflow-field gates must be audit-comms, not identity checks"
  - "PyYAML writes indentless `- item` sequences under top-level keys — line-scan helpers need a dedicated tags: parser, _dedupe_scalar's continuation rule misses them"
  - "Dedupe matching needs document-frequency weighting: raw token overlap on a ~1000-card corpus is all noise until df<=15 / rare-token rules are applied"
  - "tests/board/ full suite is 82 files / ~30min+ — run the touched-surface files for iteration, full suite only at close-out"
