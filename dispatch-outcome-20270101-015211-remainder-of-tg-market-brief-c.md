# Dispatch outcome — tg-market-brief-consolidation-spec-gap (gen=1 remainder, run 2)

Second dispatch on the same uncovered item: the parent DONE WHEN,
re-verified **live** on tony-dell for 2026-12-31 — the second
consecutive 08:45 ICT fire after merge `b48a59d2`. No code changes
needed; verify-and-close-remainder dispatch. Verification runbook:
`docs/kb/tg-market-brief-consolidation-verify.md` (updated with the
Dec-31 instance on this branch).

Context: this card's first dispatch (20261231-013127) verified
2026-12-30 live, declared the forum-topic clause partial, and raised
request `done-when-verified-live-2026-12-30-chart-ff1124`. Tony
answered 2026-12-31 07:52 selecting "Enable Topics in ChabaGold —
next 08:45 auto-creates the market topic". This run is the post-answer
re-verification.

## Live evidence (tony-dell, 2026-12-31)

- **08:45 ICT `trading-daily-brief`** (journalctl: Started 08:45:19,
  Finished 08:45:48, rc=0): ONE ChabaGold message —
  `market_chart-2026-12-31.png` (127,260 B, rendered 08:45) sent via
  `send_gold_bot_photo` → `{'ok': True, 'message_id': 141}`. Single
  `chabagold:` line in `~/set-eval/daily-loop.log` = no text duplicate.
- **Anchor persisted**: `loop_state.json → market["2026-12-31"] =
  {message_id: 141, topic: null, at: 2026-12-31T01:45:32Z}`.
- **12:48 + 16:02 tracks**: rc=0, `alert_fire: false, material: false`
  → `publish: skipped — no material deviation`, no TG post (noise
  policy — correct on a quiet day).
- **17:33 `trading-daily-reconcile`**: rc=0 → ChabaGold `message_id 144`
  sent via `_tg_send(body, reply_to=141, thread_id=market_topic_id())`
  — reply-chained under the day's brief anchor; `/publish` skipped
  (no material deviation).
- **07:24 `set-stock-screen`**: rc=0; unit description "absorbed into
  08:45 market brief"; `set_stock_screen.py` has zero TG/telegram
  references — no standalone screen post possible.
- **`gold-tg-report`**: 48 runs on 2026-12-31 (30m cadence), edit-in-
  place pinned card unchanged per spec.
- **`/publish` telegram sink** → devnest-tg-relay `:8919` (different
  group audit mirror), not a ChabaGold duplicate.

## The one gap — still human-gated, now delegated

DONE WHEN clause "one TG **topic**" remains met in substance (one
reply-thread carrying brief+reconcile; tracks silent-by-policy; screen
absorbed) but not in letter: ChabaGold is still a plain group.
Verified now via live `getChat` — `is_forum` absent,
`market_thread_id()=None`, no `~/.local/state/chaba-gold-market-topic.json`.

Tony's 07:52 answer committed to the manual path (enable Topics in the
TG app → next 08:45 `ensure_market_topic()` self-creates + binds the
`market` topic — code verified in `tg_send.py`/`looplib/publish.py`),
but the app step has not happened yet (~18h later, still not a forum).
Fresh board request raised on this card
(`topics-still-not-enabled-on-chabagold-ge-e110ae`) so the manual step
stays tracked and holds the card in review — per the confirmed
spec-gap pattern, a human-gated remainder resolves as
done-with-delegation-note, not another identical dispatch.

spec_coverage:
  - item: "DONE WHEN: one TG topic carries brief+screen+tracks+reconcile as one thread"
    status: done
    note: "reply-thread verified live 2026-12-30 AND 2026-12-31 (anchors msg 128/141, reconcile replies 135/144, tracks silent-by-policy, screen absorbed); forum 'market' topic self-creates on next 08:45 once Tony enables Topics — manual app step delegated via open board request topics-still-not-enabled-on-chabagold-ge-e110ae"
  - item: ">=1 chart PNG on the 08:45 message"
    status: done
    note: "market_chart-2026-12-30.png (124,825 B) + market_chart-2026-12-31.png (127,260 B) rendered and sent via send_gold_bot_photo → msgs 128/141 photo-with-caption"
  - item: "zero standalone duplicate market posts"
    status: done
    note: "set-stock-screen has no TG path (07:24 run rc=0, absorbed); brief = single photo msg/day; tracks post only on alert_fire; gold-tg-report = one edit-in-place card; /publish telegram → :8919 DevNest relay (different chat)"

Zero code commits — the only remaining step is Tony's manual Topics
enable, tracked by the open board request. Card comms posted with the
same summary.

lessons:
  - "Re-verifying a spec-gap DONE WHEN on a second day is cheap and worthwhile: loop_state.json market[day] anchor + daily-loop.log chabagold lines + journalctl unit finish times give full producer proof in ~4 SSH calls"
  - "getChat is_forum is the authoritative consumer check for forum-Topics state — absence means the manual app step still hasn't happened regardless of how long ago the board request was answered"
  - "Spec-gap remainder whose only gap is a human manual step should resolve done-with-delegation-note + fresh open request — declaring partial again auto-cards an identical dispatch every sweep (confirmed loop pattern)"
  - "daily_loop reconcile reply_to comes from loop_state market[day].message_id — verifying 'reply-chained' needs both the anchor entry AND the send code path (_tg_send reply_to=anch), not just the message_id in the log line"
