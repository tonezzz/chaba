# TG report system — assessment & consolidation design

Date: 2026-12-29 · Card: `tg-report-system-consolidation` (KNB-3143)
Tony ask (2026-12-23): "assess all tg reports, add this report and give me
an outline of a good efficient report system out of all of our reports.
Including rendered image (trendline, market cap, etc.)."

This document is the assessment + target outline. It supersedes nothing;
the channel map it builds on is `tg-channels-control-surface`
(ada-cms-pages / wiki `Infrastructure:TG-Channels-Control-Surface`).

## 1. Verified inventory

Sources: `docs/ssot/infrastructure/ssot.jobs.yml`, job scripts, and
`scripts/board/publication.py`. "TG?" = does a Telegram message actually
result (page-only jobs excluded).

### Market / trading producers

| Job | When (ICT) | TG surface today | Transport |
|---|---|---|---|
| gold-tg-report | */30min | ChabaGold group, edit-in-place card | @ChabaGoldBot direct (`tg_send.py`) |
| gold-watch | */30min | ChabaGold/DM, state-change alerts only | gold bot → ada-tg-relay :8911 fallback |
| gold-report-watchdog / gold-ext-watchdog | continuous | DM/group dead-man alerts | gold bot / ada relay :8911 |
| set-stock-screen | 07:20 | ChabaGold buy-zone card | devnest relay :8919 (signature-gated) |
| trading-shadow-alerts | on transition | 'SET stocks' topic + board | /publish milestone → :8919 + tg_send |
| trading-daily-brief | 08:45 | 'SET stocks' TG topic + ChabaGold | /publish → :8919 thread 287; tg_send direct |
| trading-daily-track-midday | 12:45 | ChabaGold TG **only on material deviation** | tg_send + /publish |
| trading-daily-track-close | 16:00 | same, material-only | tg_send + /publish |
| trading-daily-reconcile | post-close | /publish milestone only on material deviation | /publish → :8919 |
| set-pump-watch | 18:45 | ChabaGold, only when flags exist | tg_send |
| vi-paper-refresh | quarterly | ChabaGold promotion alerts | tg_send |
| ada-market-report | 06:45 | none — feeds the 07:05 daily brief (data, not a TG report) | — |
| market-calls-score | 07:25 | none — scorecard page | — |
| portfolio-morning-advice | 07:00 | none — Education page | — |

### Portfolio producers

| Job | When | TG surface | Transport |
|---|---|---|---|
| portfolio-morning-digest | 07:00 | ChabaGold "My-Portfolio" digest **+ PNG chart** (merged 2026-12-29, PR #427) | tg_send direct / :8919 fallback |
| portfolio-pulse | 07:15 | none — `docs/reports/portfolio-pulse-*.md/json` | — |
| portfolio-my-page | page | CMS page | — |
| market-calls-score | 07:25 | scorecard page | — |

### News producers (the overlap cluster)

| Job | When | Surface |
|---|---|---|
| wp-news-fetch | hourly :00 | WP news CPT (source) |
| wp-news-digest | hourly :20 | WP news digest page/CPT |
| wp-news-morning-brief | 08:00 | private WP page `ai-morning-brief` |
| wiki-market-news-digest | 07:30 | wiki `News/Desks/Markets/<date>` via /publish kind=news |
| market-news-refresh | hourly :10 | `<!-- market:news -->` block on market-report page |
| ada-market-report | 06:45 | market-report page auto block (input to brief) |

Six jobs touch "news"; three produce a Tony-facing digest of overlapping
content (wp-news-digest, wiki-market-news-digest, wp-news-morning-brief).

### Ops / alert producers

| Job | Cadence | TG today |
|---|---|---|
| ops-health-report | 15min | page/report (ada-voice script) |
| kanban-notify / nest-queue-watch / devin-dispatch-tg-watch | 5–15min | **file→comms-digest batching** (decision 2, 2026-12-19); live TG only on rollback env |
| gmail-mail-watch / hotmail-mail-watch | hourly | board_notify tg → ada-ha group -5410424865 |
| gmail-netdata-digest / digest-engine-tierc-mail / mail-finance-digest | scheduled | email + board_notify tg → ada-ha group |
| chaba-unattended-report | 08:30 | ONE /publish milestone → TG |
| report-ledger-nightly / report-delivery-digest | nightly | /publish milestone on transitions |
| flood-alert / rika-wx-alert | event/60s | HA/ntfy push, not TG |
| system-report-watchdog / ci-master-transition-watch / devin-dispatch-watch | hourly/on-transition | board card / inbox / HA push |
| devnest-report-feed / chaba-report-feed | 15m/hourly | feed pages, not TG |
| weekly-digest | Mon 07:00 | CMS page digest-weekly |
| ada-morning-brief | 07:35 | Tony DM via ada-tg-relay :8911 |

## 2. Findings vs the five stated problems

1. **"No rendered images anywhere" — partially stale.** Two image paths
   already exist and are live:
   - `experiments/portfolio-snapshot/live/portfolio_chart.py`
     (matplotlib, Agg): NW trendline + allocation bar →
     `portfolio_digest.py` appends `~/bank-harvest/portfolio_history.jsonl`
     and sends via `tg_send.send_gold_bot_photo`. Verified live 2026-12-23
     (ChabaGold msg_id 73).
   - `scripts/ops/tg_card_render.py`: HTML template → headless Chrome PNG
     → `meta.tg_photo_path` on /publish; `daily_loop.py` already renders
     the T1b trendline status card this way.
   - Transport support is done on both paths: gold bot `sendPhoto`
     (multipart, `tg_send.py`), devnest relay `/send` `photo_path`
     (`devnest-tg-relay.py` `_send_photo`), and `TelegramSink` falls back
     to text if the photo fails. The card's "relay needs photo extension"
     is already satisfied.
   Remaining gap: only 2 of ~15 daily TG reports carry an image; the
   market brief, gold card, and news digests are still text-only.
2. **4 portfolio surfaces — confirmed, actually 5.** TG digest (07:00),
   `portfolio-morning-advice` (Education page), `portfolio-my-page` (CMS),
   `portfolio-pulse` (daily report md/json), `market-calls-score`
   (scorecard page). They read overlapping sources (TNS statement,
   set_positions_live, ledgers) with different freshness.
3. **News overlap — confirmed and worse than stated.** Three Tony-facing
   digests plus two page-block refreshers plus the market-report page
   itself. wp-news-digest (hourly) and wiki-market-news-digest (daily)
   draw from the same `news-feeds.json` registry + WP news CPT.
4. **Transports fragmented — confirmed, 4 doors:**
   - @ChabaGoldBot direct Bot API (`tg_send.py`, tony_dell) → ChabaGold
     group -5509945331, optional `GOLD_TG_THREAD_ID` forum topic.
   - devnest-tg-relay :8919 (tony_dell loopback) → DevNest forum
     supergroup, topic-routed; used by /publish TelegramSink and as
     fallback for gold jobs (thread 287 'gold-trade').
   - ada-tg-relay :8911 (idc03 loopback, @ChabaClawBot) → Tony DM +
     ada-ha group -5410424865 + ChabaGold (mention-gated); used by
     board_notify tg, ada-morning-brief, mail watches.
   - board_notify channels ha/yomi/ntfy/file/tg — the alert fan-out.
   Plus /publish's TelegramSink → :8919 for milestone/news/alert.
5. **Freshness unstated — confirmed.** Only `portfolio_digest.py` tags
   `·live` marks; the gold card overlays live prices on EOD medians but
   doesn't label which number is which; trading marks distinguish
   `set_intraday → EOD → stored` internally (`mark_src`) but the TG text
   doesn't surface it; statement-derived data (TNS monthly, KAsset NAV)
   is never labeled as such in TG.

Additional finding: the three 5-min watchers were already de-spammed by
decision 2 of tg-channels-control-surface (file→digest batching), but a
merge regression reverted it once (`tg-watcher-batch-flip-reverted`,
fixed 2026-12-25). Current `ssot.jobs.yml` shows `channel=file` again —
verify rendered units on idc03 still match before assuming quiet.

## 3. Target design (the outline, verified against what exists)

### (a) Canonical event — extend PublicationEvent, don't build a new bus

`/publish` already is the fan-out door (WP, wiki, news CPT, board comms,
json ledger, Telegram). Its event has `kind, title, body, source,
confidence, visibility, evidence, media/artifacts, meta, occurred_at,
idempotency_key`. The proposed ReportEvent is an **additive extension**:

```
ReportEvent = PublicationEvent + {
  sections:  [{heading, body, freshness?}],   # structured body parts
  artifacts: [{type: "text"|"png"|"html", ref|path, caption?}],
  sources:   ["set_intraday", "tns-statement-2026-11", ...],
  freshness: {as_of: ISO, kind: live|eod|stmt|weekly|quarterly},
  actions:   [{label, url|command}]           # deep links
}
```

`media`/`artifacts` already accept refs; `meta.tg_photo_path` already
triggers sendPhoto. Work = schema fields + a markdown renderer that
emits the freshness badge + a `freshness` lint in `validate_event`
(warn when a `report`/`news` kind lacks `freshness.kind`). Producers keep
their own renderers; the door owns transport.

### (b) Three TG surfaces

| Surface | Where | Contents (producer → slot) |
|---|---|---|
| **Market brief** | ChabaGold group, forum topic `market` | 08:45 consolidated brief = trading-daily-brief + set-stock-screen card + gold-tg-report pinned card + track-midday/close deviations folded in as thread replies + wiki-market-news-digest news section (replaces 3 news digests on TG; pages keep their own surfaces) |
| **Portfolio** | ChabaGold group, forum topic `portfolio` | 07:00 portfolio-morning-digest + allocation/NW chart (done) + vi-paper/set-pump-watch alerts as thread replies; pages (my-page, morning-advice, calls-score) stay linked, not duplicated |
| **Ops/alerts** | ada-ha group -5410424865 (the designated ops surface per control-surface doc) + Tony DM for ada brief | watchers already batched→digest; mail digests x3 consolidate to one daily ops mail digest; watchdogs/CI/flood stay event-driven but material-only; chaba-unattended-report + report-delivery-digest fold into the 08:30 ops block |

Rationale for keeping two groups: ChabaGold is the market/portfolio
broadcast lane Tony designated 2026-12-16; ada-ha is the conversational
front door + ops events. Merging them would re-create the spam problem
decision 2 solved. "One TG topic per surface" = three forum topics inside
ChabaGold (`GOLD_TG_THREAD_ID` per emitter, or per-message
`message_thread_id`) + the existing ada-ha ops group.

### (c) Image pipeline — extend what exists, don't rebuild

- Charts (sparklines, bars, mark tables): matplotlib Agg —
  `portfolio_chart.py` is the pattern (stdlib+matplotlib, ~120 lines).
  Add `market_chart.py` in the lab: NW + XAU-THB + SET50 sparklines,
  allocation market-cap bar (already written), per-position mark table
  rendered as a styled PNG via the tg_card_render HTML path if tables
  look better there.
- Styled cards: `tg_card_render.py` HTML→Chrome→PNG, cataloged in
  `docs/kb/tg-card-catalog.md` — extend the catalog, don't fork it.
- Delivery: `send_gold_bot_photo` (gold bot) for ChabaGold topics;
  `/publish meta.tg_photo_path` for relay-routed events. Both verified.
- Cadence rule: ≥1 chart per *daily* report; 30-min gold card stays
  text (edit-in-place bandwidth), charts only on the 08:45 brief and
  07:00 portfolio digest.

### (d) Freshness badge

Every TG number gets a suffix tag rendered from `freshness.kind`:
`·live` (intraday feed), `·EOD` (prior close), `·stmt` (broker
statement, label month), `·NAV` (fund NAV date), `·wk`/`·qtr` for
periodic. Enforced by the schema lint in (a); backfill the top 5
producers first (portfolio digest already has `·live`).

### (e) Edit-in-place & threading

- gold-tg-report keeps its 30-min edit-in-place card — it IS the market
  surface's live tile; no change.
- track-midday/close already fire material-only; route their TG +
  /publish into the market topic as threaded replies under the day's
  brief (`parent`/`tg_thread_id` meta exists) instead of standalone posts.
- trading-daily-reconcile 17:30 folds into the same thread as the
  post-close update of the brief.

### (f) Migration order (incremental, lowest-risk first)

1. **Portfolio digest chart** — DONE in code (PR #427 merged); verify the
   07:00 send carries the photo on tony_dell, then done.
2. **Freshness badges** on portfolio digest + gold card + daily brief
   (schema fields + 3 emitter edits).
3. **Market brief consolidation** — merge set-stock-screen +
   trading-daily-brief into one 08:45 message w/ `market_chart.py`
   sparkline PNG; gold card stays pinned above it in the same topic.
4. **News dedupe on TG** — wiki-market-news-digest stops posting to TG
   (kind=news currently fans to telegram); its content becomes a section
   of the market brief. wp-news-digest stays page-only (it already is).
5. **Ops consolidation** — one daily ops digest block (unattended-report
   + delivery-digest + mail-digest rollup) at 08:30; verify the three
   watchers' rendered units still have `channel=file`.
6. **4→1 portfolio surfaces** — TG digest links the pages; pages keep
   their jobs but cross-link; no TG duplication added.

## 4. Follow-up cards filed

See card comms — phases 2–5 above are carded separately so this card can
close on the assessment+design deliverable.

## 5. Open questions for Tony (non-blocking)

- Forum topics inside ChabaGold vs. three separate groups — topics are
  cheaper (one group, `GOLD_TG_THREAD_ID`), recommended.
- Should the news digest keep a TG presence at all, or is the market
  brief section enough? (recommend: section only — kills the 3rd news
  surface on TG)
- ada-morning-brief stays a Tony DM (persona lane) — confirm it should
  NOT move into the ops group.
