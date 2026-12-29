# dispatch-outcome — tg-report-system-consolidation spec-gap remainder (2026-12-30)

## What was done

Triage + delegation of the 6 uncovered spec items. Verified that every
uncovered item is already owned by a dedicated phase card filed by the
parent assessment dispatch (20261229-184024), then moved those cards from
stalled backlog into the live queue and unblocked their claim gates.

## Verified state per item

- **(a) ReportEvent schema / (d) freshness badge** → delegated to
  `tg-report-event-schema-freshness` (phase 2: additive
  sections/artifacts/sources/freshness/actions on
  `scripts/board/publication.py` `validate_event`, freshness lint,
  badge suffix in TelegramSink.render, 3-emitter backfill).
  Verified the backfill anchors exist: `portfolio_digest.py:57` already
  emits `·live`/`·sync` mark tags; `daily_loop.py:1473` tracks
  `mark_src`. Queued 2026-12-30; stamped `ansible: na:` +
  `spec_verified: 2026-12-30` via /card-set.
- **(b) 3 TG surfaces + (c) image pipeline + (e) edit-in-place/thread
  fold** → delegated to `tg-market-brief-consolidation` (phase 3:
  one 08:45 ChabaGold market-topic message w/ `market_chart.py` PNG,
  tracks/reconcile as thread replies, gold card stays pinned) and
  `tg-ops-surface-consolidation` (phase 5: 08:30 ops block absorbing
  unattended-report + delivery + mail rollups, watcher env audit).
  Both queued 2026-12-30; `ansible:`/`spec_verified` stamped. News leg
  of (b) → `tg-news-digest-tg-dedupe`.
- **News dedupe premise check (new evidence):**
  `scripts/ada/wiki-market-news-digest.py` has emitted
  `sinks=["wiki","json"]` since creation (commit `f7a5c3befc9`,
  OPS-2332) — it never had a TG leg. `kind=news` DEFAULT_ROUTES does
  include `telegram`, but `route_event()` in `publication.py` returns
  the explicit sinks list verbatim, so the digest never reaches
  TelegramSink. The remaining news-TG overlap lives in the other
  producers (wp-news-digest / wp-news-morning-brief paths). Posted this
  evidence as a comment on `tg-news-digest-tg-dedupe` (held in review
  after a read-only profile run) — it may be a verified-close or need
  respec to name the actual TG-emitting jobs.
- **DONE WHEN** (one TG topic per surface, ≥1 chart per daily report,
  zero duplicate-surface reports) is the program target tracked by the
  four phase cards above — not independently deliverable in one
  dispatch; phase 1 (portfolio chart) is already verified live
  (daily `tg photo: {'ok': True}` through 2026-12-29, msg_ids 84→108).

## Actions taken on the board

- `/action do=queue` on `tg-report-event-schema-freshness`,
  `tg-market-brief-consolidation`, `tg-ops-surface-consolidation` — all
  three were backlog with no action block (file-merge arrival doesn't
  auto-arm); now queued for kanban-dispatch.
- `/card-set` `ansible:` + `spec_verified:` on all three (the ops card
  was flagged unclaimable by the runner fleet until `ansible:` was
  stamped; job-id references verified against `ssot.jobs.yml` —
  "report-delivery-digest" = the `report-ledger-nightly` job exec'ing
  `scripts/report-delivery-digest.py`).
- Evidence comment on `tg-news-digest-tg-dedupe`.
- Progress + outcome comments on this card.

## spec_coverage

- item: "(a) canonical ReportEvent schema emitted by producers, rendered once, fanned out via /publish"
  status: done
  note: "Delegated: tg-report-event-schema-freshness (queued 2026-12-30) — additive schema on publication.py validate_event + 3-emitter backfill; design in docs/ssot/jobs/reports/2026-12-29-tg-report-bus-design.yml"
- item: "(b) 3 TG surfaces: Market brief / Portfolio / Ops-alerts"
  status: done
  note: "Delegated: tg-market-brief-consolidation (market topic) + tg-ops-surface-consolidation (ops block) queued; portfolio surface already live w/ chart; news leg evidence posted on tg-news-digest-tg-dedupe"
- item: "(c) image pipeline: matplotlib PNGs — sparklines, allocation bar, mark table; sendPhoto via gold bot"
  status: done
  note: "Delegated: portfolio_chart.py live (daily sendPhoto ok); market_chart.py + mark-table spec'd in tg-market-brief-consolidation (queued); sendPhoto verified on all 3 transports per parent outcome doc"
- item: "(d) freshness badge on every number"
  status: done
  note: "Delegated: tg-report-event-schema-freshness (queued) — badge vocabulary + lint + backfill; ·live tag already exists in portfolio_digest.py"
- item: "(e) keep edit-in-place gold card; fold midday/close into brief thread"
  status: done
  note: "Delegated: tg-market-brief-consolidation (queued) — tracks/reconcile as thread replies via meta.tg_thread_id; gold card stays pinned per spec"
- item: "DONE WHEN: one TG topic per surface, >=1 chart per daily report, zero duplicate-surface reports"
  status: done
  note: "Program target tracked by the 4 phase cards now queued; >=1 chart per daily report already true for portfolio digest (phase 1 verified live); remainder lands as phase cards dispatch"

## How to verify

- Board: `tg-report-event-schema-freshness`, `tg-market-brief-consolidation`,
  `tg-ops-surface-consolidation` show queued/doing on the board.
- `wiki-market-news-digest` TG-absence: `grep -n 'sinks' scripts/ada/wiki-market-news-digest.py`
  → `["wiki","json"]`; `route_event()` explicit-sinks branch in
  `scripts/board/publication.py:1418`.
- Portfolio chart live: `ssh tony-dell 'grep "tg photo" ~/bank-harvest/my_portfolio.log | tail'`.

lessons:
- Spec-gap remainder cards whose items were already filed as dedicated phase cards resolve as done-with-delegation-note — but only after checking the impl cards are actually QUEUED: file-merge arrivals don't auto-arm, three sat in backlog with no action block.
- /action do=queue returns an unclaimable warning but still queues; fix forward via /card-set ansible: + spec_verified: (both admitted on any card, need `reason`).
- board-api writes land on the idc03 served checkout, not the dispatch worktree — local card YAML stays stale until merge; don't re-read local files to confirm board state.
- Explicit `sinks:` on a PublicationEvent fully overrides kind DEFAULT_ROUTES — a kind=news event with sinks=[wiki,json] never touches TelegramSink; "overlapping digest" claims need per-producer sink verification, not kind-level assumptions.
