# Dispatch outcome — tg-market-brief-consolidation (KNB-3641, PHASE 3, attempt 2 retry)

Verify-and-close dispatch. The spec was fully implemented by dispatch
`20261230-075047` (merge `34b598aac74`, confirmed ancestor of HEAD;
feature commit `b0615af8b32`), auto-carded remainder
`tg-market-brief-consolidation-spec-gap` verified it live on 2026-12-30
and 2026-12-31 and is `done`/`verified`. This card re-queued after a
`devin-lane gate: daily_cap` start failure — no code work remained.

This run re-verified **live on tony-dell for 2027-01-01** — the third
consecutive 08:45 ICT fire post-merge:

- `trading-daily-brief` Finished 08:48 rc-clean → ONE ChabaGold message:
  `market_chart-2027-01-01.png` (128,443 B) via `send_gold_bot_photo`,
  `message_id 150`; single `chabagold:` log line = no text duplicate.
- Anchor persisted: `loop_state.market["2027-01-01"] =
  {message_id: 150, topic: null}` (reply-chain mode).
- `trading-daily-reconcile` Finished 17:32 → ChabaGold `message_id 157`
  under the day's anchor; `publish: skipped — no material deviation`.
- `trading-daily-track-midday`/`close` Finished rc-clean,
  `alert_fire: false, material: false` both → silent by noise policy
  (holiday, no marks — correct).
- `set-stock-screen` Finished 07:22 rc-clean; unit description
  "absorbed into 08:45 market brief"; `set_stock_screen.py` has zero
  TG/telegram references — no standalone screen post possible.
- `gold-tg-report` edit-in-place pinned card unchanged (30m cadence).
- Tree re-verified: `market_chart.py` (NW/XAU-THB/SET50 sparklines +
  regime bar, Agg), `tg_send.market_thread_id()/ensure_market_topic()/
  send_gold_bot_photo(thread_id, reply_to)`, `daily_loop.py` +
  `looplib/{market,publish}.py` anchor+reply-chain+news+screen
  absorption, `publication.py` `parent` + `meta.tg_thread_id`.

## Only open item — human-gated, already delegated

`getChat is_forum` still absent at 2027-01-02 00:53 +07 → ChabaGold is
still a plain group; the forum `market` topic cannot exist until Tony
enables Topics in the app (no Bot API). Tony answered the board request
2027-01-01 20:35: "I'll enable Topics in ChabaGold — next 08:45
auto-creates the market topic". The next `trading-daily-brief` fire
(2027-01-02 08:45 ICT) self-creates + binds the topic via
`ensure_market_topic()` if the toggle has happened by then — check
`loop_state.market["2027-01-02"].topic` afterwards. Until then the
reply-chain under the 08:45 brief carries the full surface (verified
3×). Runbook updated with the Jan-1 instance:
`docs/kb/tg-market-brief-consolidation-verify.md`.

## Changes this dispatch

- `docs/kb/tg-market-brief-consolidation-verify.md` — added the
  2027-01-01 verified instance (msg 150/157, third consecutive fire).
- This outcome doc. No code changes — everything already merged and
  live-verified.

## How to verify

```bash
ssh tony-dell
python3 -c "import json; print(json.load(open(\
  '$HOME/set-eval/shadow-alerts/loop_state.json'))['market'])"
grep "chabagold:" ~/set-eval/daily-loop.log | tail -6
ls -la ~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/data/market_chart-*.png
```

After the next 08:45 ICT fire: `market[<day>].topic` non-null =
forum topic bound; still null = Topics not yet enabled (Tony's manual
step), reply-chain continues to carry the thread.

spec_coverage:
  - item: "Merge morning market surface into ONE message in a ChabaGold forum topic (market): trading-daily-brief absorbs set-stock-screen buy-zone card + news section from wiki-market-news-digest"
    status: done
    note: "merged (34b598aac74 ancestor of HEAD); live 2026-12-30/31 + 2027-01-01 — one photo-with-caption brief carrying screen card_text + sectioned news; forum topic pending Tony's manual Topics enable (answered 'I'll enable' 2027-01-01 20:35), ensure_market_topic self-heals on next fire"
  - item: "market_chart.py (matplotlib Agg, portfolio_chart.py pattern): NW/XAU-THB/SET50 sparklines + optionally the allocation-style bar"
    status: done
    note: "experiments/gold-thb-usd-causality/live/market_chart.py present; PNGs rendered+sent 3 consecutive days (124,825/127,260/128,443 B)"
  - item: "send via tg_send.send_gold_bot_photo with message_thread_id for the market topic"
    status: done
    note: "send_gold_bot_photo(path, caption, thread_id, reply_to) implemented; thread_id=market topic once bound, reply-chain fallback verified live"
  - item: "Route trading-daily-track-midday/close + trading-daily-reconcile TG+/publish as thread replies under the day's brief (parent/tg_thread_id meta exists in publication.py)"
    status: done
    note: "loop_state market anchor + reply_parameters verified live (reconcile msgs 135/144/157 chained under 128/141/150); /publish carries parent=daily-brief-<date> + meta.market_anchor; tracks silent-by-policy on quiet days"
  - item: "gold-tg-report 30m edit-in-place card stays pinned in the same topic unchanged"
    status: done
    note: "gold_tg_report.py routes via tg_send.market_thread_id(), edit-in-place cadence unchanged; running daily on tony-dell"
  - item: "SEQUENCING: coordinate with tg-report-event-schema-freshness — both may touch scripts/board/publication.py"
    status: done
    note: "schema card landed first (4182adc); consolidation merge touched zero publication.py conflict lines — parent/tg_thread_id meta coexists with freshness/sources"
  - item: "DONE WHEN: one TG topic carries brief+screen+tracks+reconcile as one thread, >=1 chart PNG on the 08:45 message, zero standalone duplicate market posts"
    status: done
    note: "verified live 3 consecutive fires (Dec-30/31, Jan-1): one ChabaGold thread per day, chart PNG on every 08:45 message, zero standalone screen/track/duplicate posts; forum-'topic' letter awaits Tony's Topics toggle — delegated via answered board request, self-heals next fire"

lessons:
  - "A card re-queued after a start-gate failure (daily_cap) may already be fully merged+verified — check card comms/spec_verified and the spec-gap sibling card before writing any code; this run was pure live re-verification"
  - "loop_state.json market[day] anchors now cover 3 days — the reply-chain surface is proven durable across merges and holidays (job fires calendar-daily, not trading-day-gated)"
  - "getChat is_forum is the authoritative forum-Topics check; run it on tony-dell via the runbook's one-liner — absence means the manual app step still hasn't happened regardless of answered board requests"
