# dispatch-outcome — tg-report-system-consolidation assessment (2026-12-29)

## What was done

Delivered the assessment + consolidation outline Tony asked for on
2026-12-23. Inventoried all ~30 TG-producing jobs from
`docs/ssot/infrastructure/ssot.jobs.yml` + job scripts +
`scripts/board/publication.py`, verified each against live code, and
corrected several stale premises in the card spec.

## Deliverables (committed on dispatch branch, 40cce907c6b)

- `docs/reports/tg-report-system-assessment-2026-12-29.md` — full
  verified inventory (producer → cadence → TG surface → transport),
  findings vs the 5 stated problems, target design (a–f), migration
  order, open questions.
- `docs/ssot/jobs/reports/2026-12-29-tg-report-bus-design.yml` —
  decision record (verified findings, decisions, migration order).

## Key verified findings (correct the spec)

- **Images are ~60% built, not absent.** `portfolio_chart.py`
  (matplotlib) merged via PR #427 — verified live on tony-dell:
  `my_portfolio.log` shows `tg photo: {'ok': True}` daily through
  2026-12-29 (msg_ids 84→108), `portfolio_history.jsonl` appending,
  `portfolio_chart.png` fresh 07:01. `tg_card_render.py`
  (HTML→Chrome PNG) already feeds `/publish meta.tg_photo_path`;
  devnest relay :8919 `/send` supports `photo_path`; gold bot
  `send_gold_bot_photo` exists. The spec's "relay needs photo
  extension" is stale — photo support is on all three transports.
- **Transports = 4 doors confirmed:** @ChabaGoldBot direct
  (`tg_send.py` → ChabaGold -5509945331, `GOLD_TG_THREAD_ID` topics),
  devnest-tg-relay :8919 (DevNest forum topics, thread 287 =
  gold-trade), ada-tg-relay :8911 (Tony DM + ada-ha -5410424865 +
  ChabaGold mention-gated), board_notify ha/yomi/ntfy/file/tg +
  /publish TelegramSink → :8919.
- **News overlap is bigger than stated:** 6 jobs, 3 Tony-facing
  digests (wp-news-digest hourly, wiki-market-news-digest 07:30,
  wp-news-morning-brief 08:00) over one feed registry.
- **Portfolio surfaces = 5**, not 4 (TG digest, morning-advice page,
  my-page, portfolio-pulse report, calls-scorecard).
- **Watchers already de-spammed:** kanban-notify / nest-queue-watch /
  devin-dispatch-tg-watch batch to comms-digest per
  tg-channels-control-surface decision 2 (current ssot.jobs.yml shows
  `channel=file`); one merge regression was fixed 2026-12-25 —
  rendered-unit drift audit is in the ops follow-up card.
- **PublicationEvent is already 80% of the proposed ReportEvent** —
  `media`/`artifacts`, `meta.tg_photo_path`, `evidence`, `occurred_at`,
  `idempotency_key` exist. Design extends it additively
  (sections/sources/freshness/actions) rather than building a new bus.

## Follow-up cards filed (all auto-armed)

- `tg-report-event-schema-freshness` — phase 2: schema fields +
  freshness badge lint + backfill 3 emitters.
- `tg-market-brief-consolidation` — phase 3: one 08:45 market-topic
  message w/ `market_chart.py` PNG; tracks/reconcile as thread replies.
  Spec notes sequencing vs the schema card (shared publication.py).
- `tg-news-digest-tg-dedupe` — phase 4a: wiki-market-news-digest drops
  its TG leg; news becomes a brief section.
- `tg-ops-surface-consolidation` — phase 5: 08:30 ops block + watcher
  unit env audit.

Phase 6 (portfolio surfaces 5→1 on TG) needs no card — it falls out of
the migration (pages cross-link, no TG duplication added).

## spec_coverage

- item: "ASSESSMENT of all TG producers"
  status: done
  note: "docs/reports/tg-report-system-assessment-2026-12-29.md §1 — every named producer inventoried with cadence, surface, transport; verified against ssot.jobs.yml + code, not memory."
- item: "(a) canonical ReportEvent schema emitted by producers, rendered once, fanned out via /publish"
  status: partial
  note: "Design delivered: extend existing PublicationEvent additively (sections/artifacts/sources/freshness/actions). Implementation carded as tg-report-event-schema-freshness — this dispatch is assessment+outline per the card title."
- item: "(b) 3 TG surfaces: Market brief / Portfolio / Ops-alerts"
  status: partial
  note: "Surface map + producer→slot assignment designed (ChabaGold market+portfolio forum topics, ada-ha ops group). Implementation split across tg-market-brief-consolidation + tg-ops-surface-consolidation + tg-news-digest-tg-dedupe."
- item: "(c) image pipeline: matplotlib PNGs — sparklines, allocation bar, mark table; sendPhoto via gold bot"
  status: partial
  note: "Verified existing: portfolio_chart.py live w/ daily photo sends; tg_card_render.py + relay/gold-bot sendPhoto all working. market_chart.py + mark-table card spec'd in tg-market-brief-consolidation."
- item: "(d) freshness badge on every number"
  status: partial
  note: "Badge vocabulary (·live/·EOD/·stmt/·NAV/·wk/·qtr) + lint designed; backfill carded in tg-report-event-schema-freshness."
- item: "(e) keep edit-in-place gold card; fold midday/close into brief thread"
  status: partial
  note: "Design confirmed (gold card stays pinned live tile; tracks/reconcile → thread replies). Implementation in tg-market-brief-consolidation."
- item: "(f) migrate incrementally — portfolio digest first, then market brief"
  status: done
  note: "Phase 1 verified complete live (photo sends ok daily through 2026-12-29); remaining phases carded in order."
- item: "DONE WHEN: one TG topic per surface, >=1 chart per daily report, zero duplicate-surface reports"
  status: not-done
  note: "Target state of the program, not this assessment dispatch — tracked by the 4 follow-up cards; merge-sweep should keep this card's remainder visible until they land."

## How to verify

- Read the two committed docs (paths above).
- Live proof of phase 1: `ssh tony-dell 'grep "tg photo" ~/bank-harvest/my_portfolio.log | tail'` → `{'ok': True}` daily.
- Follow-up cards on the board: tg-report-event-schema-freshness,
  tg-market-brief-consolidation, tg-news-digest-tg-dedupe,
  tg-ops-surface-consolidation.

lessons:
- The card spec was written 2026-12-23; by 2026-12-29 half the image pipeline had already merged (PR #427) — always re-verify "missing capability" claims against master before designing around them.
- board_notify channel=file batching for the 3 watchers was reverted once by a merge and fixed 2026-12-25; rendered-unit env drift is a recurring failure mode — audits should diff unit env vs ssot.jobs.yml.
- /publish PublicationEvent already carries media/artifacts/meta.tg_photo_path — extending it beats building a parallel report bus.
- MDDB ada-cms-pages `/v1/get` needs POST {collection,key,lang}; GET returns EOF — the tg-channels-control-surface decision doc lives there, not in the repo.
