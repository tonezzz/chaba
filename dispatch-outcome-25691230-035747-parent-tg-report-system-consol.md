# Dispatch outcome — tg-market-brief-consolidation (KNB-3641, PHASE 3)

Parent: tg-report-system-consolidation. One commit on
`dispatch/25691230-035747-parent-tg-report-system-consol`:
`b0615af8b32` — 8 files, +633/-87.

## What changed

**`experiments/gold-thb-usd-causality/live/market_chart.py` (new)** —
matplotlib Agg renderer (portfolio_chart.py pattern): three sparkline
panels — NW trend (~/bank-harvest/portfolio_history.jsonl), XAU-THB
(xau_usd x usd_thb inner-joined), SET50 — plus an optional horizontal
bar of SET buy-zone counts (BUY_ZONE/ABOVE/BELOW) from
set50_stock_screen.json. Panels drop out gracefully; verified render
(124 KB PNG, 400 pts XAU-THB/SET50, 6 NW pts).

**`experiments/gold-thb-usd-causality/live/tg_send.py`** — added
`thread_id`/`reply_to` params to `send_gold_bot` +
`send_gold_bot_photo` (reply_to → reply_parameters),
`market_thread_id()` (env GOLD_TG_MARKET_THREAD_ID → state file
~/.local/state/chaba-gold-market-topic.json), `ensure_market_topic()`
(createForumTopic + persist binding, idempotent), and
`delete_gold_bot_message()` for topic-migration cleanup.

**`experiments/trading-strategy-eval/daily_loop.py`** —
- 08:45 brief now sends ONE message: `market_chart-<day>.png` as
  photo-with-caption via `send_gold_bot_photo` (caption =
  `market_brief_text`, ≤1000 chars: regime + ≤4 actionable plans +
  `Screen <date>: N BUY ZONE (names) · SET50 above/BELOW sma200` +
  `News:` line with ≤3 items, one per wiki-desk section, titles
  truncated at 60 chars; news items drop first then plans shrink under
  the caption budget). Text-only fallback keeps the anchor alive.
- The caption/message_id is persisted as `loop_state["market"][day]`
  — the day's thread anchor.
- `track` (midday/close, material-deviation gated as before) and
  `reconcile` TG posts now pass `reply_to=<anchor>` + market
  `thread_id` — reply-chain under the brief. Their /publish events
  carry `parent=daily-brief-<date>` + `meta.market_anchor`.
- /publish body is now the long-form consolidated text (full brief +
  screen `card_text` + sectioned news links, ≤3400 chars).
- News section reads the wiki-market-news-digest leaf
  `News/Desks/Markets/<day>` via public api.php (falls back to the
  previous day's leaf; one item per section Gold/FX-THB/SET/Oil/Macro).
- Screen section reads `data/set50_stock_screen.json` (mtime-fresh
  ≤26h — its `date` field is the last TRADING day and legitimately
  lags weekends).
- `brief_card_text` gained `extra_lines`/`max_actionable` params
  (backward compatible); `publish_event` gained `parent`.
- Chart render shells out to **system python3** — the lab .venv has
  no matplotlib (portfolio_digest precedent).

**`experiments/gold-thb-usd-causality/live/set_stock_screen.py`** —
standalone TG card REMOVED (was DevNestHA thread 393 edit-in-place);
`card_text` now persisted into SCREEN_JSON for the brief to absorb;
dead state/relay/signature code removed; wiki + CMS publishes
unchanged.

**`experiments/gold-thb-usd-causality/live/gold_tg_report.py`** —
30m edit-in-place card routes into the market topic via
`market_thread_id()`; on first run after a topic binding appears it
re-posts into the topic and best-effort deletes the stale main-chat
copy (state gains `topic`). Edits unchanged (message_ids are
chat-unique).

**`docs/ssot/infrastructure/ssot.jobs.yml`** — set-stock-screen +
trading-daily-brief/track/reconcile notes updated to the consolidated
surface; `systemd/generated/tony_dell/set-stock-screen.{service,timer}`
re-rendered (Description only). `jobs-render-drift.py --repo-only`:
7 ok, 0 fail.

## Key finding — ChabaGold is NOT a forum

`createForumTopic` on group -5509945331 returns HTTP 400 "the chat is
not a forum". Board request `chabagold-5509945331-is-a-plain-group-no-3de2ca`
asks Tony to enable Topics (Group → Edit → Topics). **Until then the
implementation reply-chains**: the brief anchor + track/reconcile
`reply_parameters` produce the same one-thread surface in the main
chat — verified live (anchor msg 123 → reply 124, test messages
deleted after). Once Topics are enabled, the first 08:45 brief
self-creates + binds the `market` topic (`ensure_market_topic`) and
everything routes into it with zero further changes.

## Verification done

- `market_chart.py` rendered a real PNG from tier data.
- `daily_loop.py brief --dry-run` clean end-to-end (22 plans).
- `market_brief_text` output checked: 752 chars with screen+3 news
  items; bare fallback 335 chars.
- `news_items` live-fetched today's wiki leaf (Gold/FX-THB/Oil items).
- `send_gold_bot_photo` + `reply_parameters` verified against the real
  API (send → message_id → deleteMessage, all ok).
- `screen_summary`/`screen_brief_line` unit-checked (stale→None,
  fresh→parsed).
- `jobs-render-drift.py --repo-only` clean; SSOT validation passed on
  commit.
- All py_compile clean.

## How to verify after merge

Jobs run from `~/CascadeProjects/chaba` on tony-dell (exec checkout,
hourly chaba-repo-sync). Tomorrow 08:45 ICT: one ChabaGold message
with chart + consolidated caption; 12:45/16:00 tracks and 17:30
reconcile appear as replies under it; no standalone set-stock-screen
card at 07:20 (check ~/set-eval/screen.log + the group).

spec_coverage:
  - item: "Merge morning market surface into ONE message in a ChabaGold forum topic (market): trading-daily-brief absorbs set-stock-screen buy-zone card + news section from wiki-market-news-digest"
    status: done
    note: "b0615af — one photo-with-caption carries brief+screen+news; literal 'market' forum topic self-creates once Tony enables Topics (board request pending); reply-chain delivers the one-thread surface meanwhile"
  - item: "market_chart.py (matplotlib Agg, portfolio_chart.py pattern): NW/XAU-THB/SET50 sparklines + optional allocation-style bar"
    status: done
    note: "new live/market_chart.py — 3 sparklines + zone-count bar; PNG verified"
  - item: "send via tg_send.send_gold_bot_photo with message_thread_id for the market topic"
    status: done
    note: "send_gold_bot_photo(path, caption, thread_id, reply_to); thread_id = market topic when bound, else main chat"
  - item: "Route track-midday/close + reconcile TG+/publish as thread replies under the day's brief (parent/tg_thread_id meta exists in publication.py)"
    status: done
    note: "reply_parameters under loop_state market anchor + parent=daily-brief-<date>/meta.market_anchor on /publish; tg_thread_id meta deliberately NOT set — it feeds the DevNestHA relay, a ChabaGold topic id would misroute there"
  - item: "gold-tg-report 30m edit-in-place card stays pinned in the same topic unchanged"
    status: done
    note: "routes into market topic via market_thread_id(); one-time migration re-posts + deletes stale copy; edit-in-place logic untouched"
  - item: "SEQUENCING: coordinate with tg-report-event-schema-freshness — both may touch scripts/board/publication.py"
    status: done
    note: "zero publication.py changes needed (parent/tg_thread_id meta already existed); sibling card still backlog — emitter-file edits are in non-overlapping regions"
  - item: "DONE WHEN: one TG topic carries brief+screen+tracks+reconcile as one thread, >=1 chart PNG on the 08:45 message, zero standalone duplicate market posts"
    status: partial
    note: "code-complete + mechanism verified live; literal forum topic awaits Tony enabling Topics on ChabaGold (request chabagold-5509945331-is-a-plain-group-no-3de2ca); first real fire tomorrow 08:45 ICT on tony-dell"

lessons:
  - "The gold-lab .venv has NO matplotlib — chart renderers must shell out to system python3 (portfolio_digest precedent); daily_loop._market_chart_png does exactly this"
  - "ChabaGold (-5509945331) is a plain group, not a forum — createForumTopic 400s; reply_parameters threading works without Topics and is the correct fallback"
  - "meta.tg_thread_id in /publish feeds the devnest-tg-relay (DevNestHA chat -1003998821809), NOT ChabaGold — never put a ChabaGold topic id there; use reply_parameters via tg_send for ChabaGold threading"
  - "set_stock_screen's json `date` is the last TRADING day — freshness checks must use file mtime or Monday briefs see a 'stale' Friday screen"
  - "tg_send.send_gold_bot returns None on HTTPError (e.g. reply_to a deleted message) — callers must treat None as transport failure and fall back, not retry the same payload"
