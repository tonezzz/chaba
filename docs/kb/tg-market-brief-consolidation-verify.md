# Verifying the consolidated TG market surface (card tg-market-brief-consolidation)

How to check, from any host with `ssh tony-dell`, whether the morning
market consolidation is actually live — producer proof AND consumer proof.

## Surfaces (as of 2026-12-31)

- **ChabaGold** group `-5509945331` (@ChabaGoldBot, creds
  `~/.config/secrets/gold-tg-bot.env` on tony-dell): the consolidated
  market surface. 08:45 brief = ONE photo-with-caption (market_chart PNG);
  track-midday/close + reconcile reply-chain under it; gold-tg-report
  30m edit-in-place pinned card lives here too.
- **Forum topic `market`**: only exists once Topics are enabled on the
  group (manual app step — no Bot API). Binding state:
  `~/.local/state/chaba-gold-market-topic.json` on tony-dell;
  `GOLD_TG_MARKET_THREAD_ID` env overrides.
- **DevNest relay** `:8919` on idc03 (chat `-1003998821809`, "SET stocks"
  thread 287 / trendlines thread 393): the `/publish` milestone mirror —
  a different group's project topic, NOT a ChabaGold duplicate.

## Checks

```bash
ssh tony-dell
# 1. Topic binding / forum status
cd ~/CascadeProjects/chaba/experiments/gold-thb-usd-causality
python3 -c "import sys; sys.path.insert(0,'live'); import tg_send; \
  c=tg_send.gold_bot_creds(); t,chat,_=c; \
  print(tg_send._tg_api(t,'getChat',{'chat_id':chat})['result'].get('is_forum'), \
        tg_send.market_thread_id())"

# 2. Day anchor (message_id of the 08:45 brief + topic|null)
python3 -c "import json; print(json.load(open(\
  '$HOME/set-eval/shadow-alerts/loop_state.json'))['market'])"

# 3. Send evidence — one chabagold line per TG post, in order
 grep -n "chabagold:" ~/set-eval/daily-loop.log | tail -10

# 4. Chart artifact (proves photo-with-caption, not text fallback)
ls -la ~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/data/market_chart-*.png

# 5. Job fire proof
journalctl --user -u "trading-daily-*" --since "YYYY-MM-DD" --no-pager
```

## Reading the results

- `loop_state.market[<day>]` = `{message_id, topic, at}` — the day's
  anchor. `topic: null` = reply-chain mode (Topics not enabled);
  non-null = posts went into the forum topic.
- Brief sends ONE message: `send_gold_bot_photo` (chart) with
  `send_gold_bot` text only as fallback — a single `chabagold:` line at
  ~08:46 means no duplicate.
- Tracks post to TG ONLY on `alert_fire` (material deviation change) —
  a quiet day legitimately shows `publish: skipped — no material
  deviation` and no chabagold line. Reconcile posts daily as a reply.
- set-stock-screen has NO TG path at all (absorbed); its 07:20 run
  writing `data/set50_stock_screen.json` `card_text` IS the deliverable.

## Verified instances

- 2026-12-30 (first fire after merge b48a59d2): brief msg 128 photo at
  08:46 ICT, reconcile msg 135 reply under it, tracks silent, no
  standalone screen post, Topics still disabled → reply-chain carried
  the thread.
- 2026-12-31 (re-verified, dispatch 20270101-015211): brief msg 141
  photo at 08:45 ICT (`market_chart-2026-12-31.png`, 127,260 B),
  reconcile msg 144 `reply_to=141`, tracks silent (`alert_fire=false`
  midday+close), set-stock-screen rc=0 with no TG path, gold-tg-report
  48×/day edit-in-place unchanged. `getChat is_forum` still absent at
  2026-01-01 01:52 +07 — Topics enable remains the only open step
  (manual app step; board request
  `topics-still-not-enabled-on-chabagold-ge-e110ae`).
- 2027-01-01 (third fire, dispatch 20270102-005103): brief msg 150
  photo at 08:47 ICT (`market_chart-2027-01-01.png`, 128,443 B),
  anchor `market["2027-01-01"]={message_id:150, topic:null}`, reconcile
  msg 157 at 17:32 (`publish: skipped — no material deviation`), tracks
  silent (`alert_fire=false` both — holiday, no marks), all five units
  Finished rc-clean. `getChat is_forum` still absent at 2027-01-02
  00:53 +07 — Tony answered the topics request 2027-01-01 20:35 "I'll
  enable Topics"; next 08:45 ICT fire (2027-01-02) self-creates + binds
  the `market` topic via `ensure_market_topic()` if the app toggle has
  happened by then.
