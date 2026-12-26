# Dispatch outcome — lab-news-event-stock-study (seed events 2026-12-15: RBA gold + Motor Expo)

**Session:** devin-task-25691220-033240 on tony-dell · **Branch:** `dispatch/25691220-033240-seed-events-2026-12-15-rba-sol` · **Commit:** `463452c0cb0`

## What happened

This card's spec work was already delivered by earlier increments (OPS-2596 v0 on 2026-12-15, OPS-2607 feeds-review, OPS-2643 window study, OPS-2646-ish GDELT backfill) and merged to master. The 2026-12-19/20 dispatch attempts all died in ~4 seconds on tony-omen (`executor=claude` route, exit=1 before any work) — infra failures, zero commits, which is why the card kept bouncing. This run verified the landed state and closed the one genuine spec gap: **the hypotheses were never registered in `docs/ssot/idea-register.yml`**.

## Verified already on master (no new code needed)

- **Seeds + schema:** `experiments/fdi-sector-impact/catalog/news_events_th.jsonl` has `th-news-20261214-motor-expo-2026` (94,871 bookings +26.1% YoY, EV/hybrid ~89%, Chinese brands 8/10 — bullish, auto_assembly tags); `news_events_us.jsonl` has `us-news-20261215-rba-gold-sale` (36t, A$7.2B to FX, avg US$4140/oz — bearish, GLD + AUDUSD=X single-ticker baskets). Plus 3 promoted FDI/BOI events.
- **Engine:** `news_event_study.py` consumes the general-news catalog, reuses `event_study.py` market-model CARs + `sector_map.yml`, augments single-ticker panels on demand (GLD, AUDUSD=X, any set_stocks name), no right-edge guard for fresh events.
- **Feeds (step 3, optional):** `news_event_feeds.py` — 13 theme feeds + per-stock feeds (SET50+held TH, 14 US instruments) → `data/news_candidates.jsonl`; `news_event_promote.py`/`news_event_store.py` + board-api `/news-event` promote path.
- **Jobs live on idc03:** `news-event-feeds` (daily 06:05), `news-event-study` (daily 06:35 price refresh + CAR recompute), `news-event-rescore` (monthly window-study rescore → `data/event_news_study_history.jsonl`), `primary-source-boi` (15m). Prior `timer-alert-idc03-news-event-*` cards auto-resolved — units running clean.
- **xau lexicon sell-side fix:** already on master — spec's "uncommitted on tony-macbook" note is stale; content landed via merge `20c441e5f47` (BEAR_XAU/BEAR_XAU_TH carry sell/sale/offload/divest/central-bank-sell terms; RBA-sale headlines score −1).

## What this dispatch changed

- `docs/ssot/idea-register.yml`: +2 idea entries + `experiment_counts` family.
  - `news-event-chatter-car` → **verdict-dead**: window study NULL underpowered at n=16, GDELT-backfill re-run NULL at n=46 — "a verdict, not a failure"; lone p=0.016 cell is multiple-comparison noise.
  - `news-event-promoted-car` → **screening**: promoted-event sign_hit lane, thin-n=5, monthly rescore accumulates toward ~30-event falsification threshold.
- `docs/ssot/jobs/experiments/2026-12-20-news-event-study-register-closure.yml`: trail doc.

## Eval-path note (honest deviation)

Spec step 4 says "eval via screens harness" (`screens/run_screen.py`). The evals actually ran through dedicated event-study machinery (`research/event_news_study.py`, `news_event_study.py`) — correct tool choice: CAR/sign_hit hypotheses don't fit the harness's cross-sectional plugins (`builtin.pair_corr` etc.), so no `screens/hypotheses/*.yml` config exists or is needed. Verdicts are NULL → **no survivors → nothing wired into `set_stock_screen`/overlay gates** (nothing to feed).

## How to verify

- `git show 463452c0cb0` — register entries + trail file.
- `python3 scripts/idea-status.py` — shows `news-event-chatter-car` under verdict-dead, `news-event-promoted-car` under screening, `news-event-study: 48~ tests` in counts.
- `cat experiments/fdi-sector-impact/catalog/news_events_{th,us}.jsonl` — both seed events present.
- Live lane: `systemctl list-timers | grep news-event` on idc03; `GET /news-candidates` + `GET /news-event` on board-api.

spec_coverage:
  - item: "event-corpus schema (date, headline, tickers/sectors, direction) + seed the two events (RBA gold sale, Motor Expo 2026)"
    status: done
    note: "catalog/news_events_{th,us}.jsonl on master carries both seeds + schema fields (direction, dir_map, sector_tags, baskets); verified this dispatch"
  - item: "extend event_study.py to consume the general-news catalog and add single-stock CAR mode over set50_stocks"
    status: done
    note: "news_event_study.py on master; single-ticker panels (GLD, AUDUSD=X, set_stocks names) augmented on demand; daily news-event-study job recomputes CARs on idc03"
  - item: "optional per-stock/per-sector Google News feeds (SET50 + WATCH list) feeding the corpus"
    status: done
    note: "news_event_feeds.py has 13 theme + per-stock feeds (SET50+held TH, 14 US); news-event-feeds job daily on idc03; optional step anyway"
  - item: "register hypotheses in idea-register.yml, eval via screens harness, survivors feed set_stock_screen/overlay gates"
    status: partial
    note: "register entries added this commit; eval ran via event-study machinery not run_screen.py (CAR hypotheses don't fit screen plugins — documented); verdict NULL so no survivors and no gate wiring was possible"
  - item: "related patch: news_sentiment.py xau lexicon sell-side fix pending landing"
    status: done
    note: "already on master via merge 20c441e5f47 — spec note was stale; verified BEAR_XAU sell terms in HEAD"

lessons:
  - Repeated 4-second exit=1 dispatch failures on tony-omen were executor-route infra crashes, not work failures — check card comms for the landed-state trail before re-doing spec work; most of this card was already merged.
  - idea-register.yml flow sequences `[a, b]` break on unquoted `{th,us}` brace globs — quote data_needs strings containing them.
  - CAR/sign_hit event-study hypotheses do not fit screens/run_screen.py plugins — register `screens: []` and point findings at the dedicated study reports instead of forcing a config.
