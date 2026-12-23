# Dispatch outcome — devin-session-mining (2026-12-09)

## What the card asked vs what existed

Card spec: mine Devin session summaries -> candidate lessons upserted via
lesson-add.py (chaba-lessons), recurring process misses -> audit-miss-style
cards, weekly job suggested on tony_omen.

Found already built (card session-mining-gateway-blocked-20261207,
2026-12-08): `scripts/devin/session-mining.py` mining MDDB
`ada-ha-bank-devin-tony` + weekly systemd job `devin-session-mining` on
**idc03** (Sun 13:00) — but report-only: findings published to
`ada-cms-pages/session-mining-<date>` as proposals, nothing durable.

## What changed (commit 26a86598c63, branch dispatch/20261209-033402-…)

- `scripts/devin/session-mining.py` — new `--promote` / `MINING_PROMOTE=1`
  path. A finding promotes only when **recurring**: ≥2 cited session keys
  verified against the run's sample (LLM-cited keys intersected with real
  keys — invented citations don't count) or the same slug in ≥2 batches.
  - `kind=lesson`/`suggested_action=lesson` → `POST /lesson` upsert by
    topic slug (`lesson-<md5(topic)>`), level=working, source=`mining`.
    Existing topics are **skipped** (op:topics slug check) — curated
    lessons are never auto-appended. Caps: 3/run.
  - `kind=process-miss`/`suggested_action=card` → `POST /card`
    `audit-miss-session-mining-<slug>` backlog/low with deterministic id;
    `card_state()` dedupes (open→skip, done→report-only never reopened).
    Caps: 2/run.
  - Report gains a "Promoted this run" section; prompt now warns the
    model that recurring findings auto-file (conservative bias).
- `scripts/board/board-api.py` — `LESSON_SOURCES` += `"mining"`;
  `scripts/lesson-add.py` choices match.
- `docs/ssot/infrastructure/ssot.jobs.yml` — job exec gains `--promote`;
  note documents gates/caps and why host stays idc03 (spec suggested
  tony_omen; litellm-chaba.env + MDDB + board-api loopback all live on
  idc03, omen has none).
- `systemd/generated/idc03/devin-session-mining.{service,timer}` —
  re-rendered. Also picked up unrelated render drift:
  `mcp-fleet-report.service` (stale third ExecStart) and new
  `tony_dell/memory-recall-judge.{service,timer}` (missing units —
  test_render_jobs was red on master, now green).
- `docs/ssot/jobs/session-summary/2026-12-09-devin-session-mining-promote.yml`
  — decision/runbook record.
- `tests/devin/test_session_mining.py` — 17 unit tests, all mocked at
  `_post`/`card_state`.

## Verification

- `python3 -m unittest tests.devin.test_session_mining` — 17/17 OK.
- `tests.ops.test_render_jobs` — 35/35 OK (was failing on master before
  the tony_dell render).
- `board-api.py --selftest` — ok.
- Live door checks (read-only): `op:topics` returns 286 lesson slugs;
  `GET /card/<missing>` → 404→"missing". Live door still runs pre-merge
  `LESSON_SOURCES` — verified `source:"mining"` currently 400s, and
  `file_lesson` falls back to `source:"link"` on a source-error until
  idc03's served checkout syncs board-api.py.
- Gotcha found + fixed: board-api `actor()` only accepts
  devin|ada|chaba|tony — job files `from:"chaba"`, `session-mining`
  kept as tag/provenance (lesson-miner.py has the same latent bug:
  its `from:"lesson-miner"` calls 400 and silently use its state
  fallback).

## Not done / follow-ups

- First real promote exercise is the next Sunday 13:00 idc03 run —
  watch `ada-cms-pages/session-mining-<date>` "Promoted this run".
- `ssot.learning.*` entries deliberately not auto-written (curated);
  report surfaces candidates for manual promotion.
- Install on idc03 happens via normal render-jobs/converge flow post-merge.

lessons:
- board-api `from`/`actor` is whitelisted to devin|ada|chaba|tony — any other producer name 400s every write (lesson-miner.py's `from:"lesson-miner"` has been silently failing into its fallback).
- board-api card ids cap at 61 chars (`[a-z0-9-]`) — prefix + slug must be budgeted or create 400s.
- `render-jobs.py --host <h>` regenerates ALL of a host's units — running it surfaced two pre-existing drifts (mcp-fleet-report stale ExecStart, missing tony_dell memory-recall-judge units) that were already red on master.
- Zero-side-effect probe for write-door validation: POST with a missing required field — the error reveals whether earlier validations (e.g. `source`) passed.
