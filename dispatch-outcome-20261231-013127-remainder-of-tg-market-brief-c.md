# Dispatch outcome — tg-market-brief-consolidation-spec-gap (gen=1 remainder)

Uncovered item delivered: the parent DONE WHEN, verified **live** on
tony-dell for 2026-12-30 — the first 08:45 ICT fire after merge
`b48a59d2` (dispatch 20261230-075047). No code changes were needed; this
was a verify-and-close-remainder dispatch. Verification runbook left at
`docs/kb/tg-market-brief-consolidation-verify.md` (committed on this
branch).

## Live evidence (tony-dell, 2026-12-30)

- **08:46 ICT `trading-daily-brief`** (scheduled 08:45, rc=0, job-runs
  jsonl + journalctl): ONE ChabaGold message — `market_chart-2026-12-30.png`
  (124,825 B, rendered 08:46, no "market chart failed" in
  `~/set-eval/daily-loop.log`) sent via `send_gold_bot_photo` as
  photo-with-caption → `{'ok': True, 'message_id': 128}`. Single
  `chabagold:` line = no text duplicate (text is fallback-only).
- **Anchor persisted**: `loop_state.json → market["2026-12-30"] =
  {message_id: 128, topic: null, at: 2026-12-30T01:46:08Z}`.
- **12:45 + 16:04 tracks**: rc=0, `alert_fire: false, material: false` →
  `publish: skipped — no material deviation`, no TG post (noise policy —
  tracks only post on deviation change; nothing to thread on a quiet day).
- **17:30 `trading-daily-reconcile`**: rc=0 → ChabaGold `message_id 135`
  sent with `reply_to=128` (`reply_parameters`) — reply-chained under the
  day's brief; `/publish` carried `parent=daily-brief-2026-12-30` +
  `meta.market_anchor=128`.
- **07:21 `set-stock-screen`**: rc=0; the standalone TG/DevNest card path
  is gone from `set_stock_screen.py` (only writes SCREEN_JSON
  `card_text`) — zero standalone screen post.
- **`gold-tg-report`**: 30m edit-in-place card unchanged, still the single
  pinned surface (spec: stays unchanged).
- **`/publish` telegram sink** → devnest-tg-relay `:8919` (chat
  `-1003998821809`, project threads) — a different group's audit mirror,
  not a ChabaGold duplicate market post.

## The one gap — human-gated

DONE WHEN clause "one TG **topic**" is met in substance (one reply-thread
carrying brief+screen+tracks+reconcile) but not in letter: ChabaGold is
still a plain group. Verified now via `getChat` — `is_forum` absent,
`market_thread_id()=None`, no
`~/.local/state/chaba-gold-market-topic.json`. `ensure_market_topic()`
self-creates + binds the `market` topic on the next 08:45 run **once
Topics are enabled in the TG app** — a manual step no Bot API/dispatch
can perform. Tony's answered board request on the parent (04:26, "Enable
Topics — auto-create market topic") selected this path; the app step has
not happened yet. Fresh request raised on this card with the same two
options so the remainder stays tracked.

spec_coverage:
  - item: "DONE WHEN: one TG topic carries brief+screen+tracks+reconcile as one thread"
    status: partial
    note: "reply-thread verified live 2026-12-30 (anchor msg 128, reconcile reply 135, tracks silent-by-policy); forum 'market' topic cannot exist until Tony enables Topics in ChabaGold app — self-creates next 08:45 after; request raised on this card"
  - item: ">=1 chart PNG on the 08:45 message"
    status: done
    note: "market_chart-2026-12-30.png rendered + send_gold_bot_photo → msg 128 photo-with-caption 08:46 ICT"
  - item: "zero standalone duplicate market posts"
    status: done
    note: "set-stock-screen TG path removed (07:21 run, no send); brief = single photo msg; tracks post only on alert_fire; gold-tg-report = one edit-in-place card; /publish telegram → :8919 DevNest relay (different chat), not ChabaGold"

Zero commits of code — the only remaining step is the manual Topics
enable tracked by the open board request. Card comms posted with the
same summary.

lessons:
  - "Spec-gap DONE-WHEN verification needs live-state checks on the job host, not just code review: loop_state.json market anchor + daily-loop.log 'chabagold:' lines + job-runs.jsonl give producer proof; getChat is_forum + market_thread_id() give consumer proof"
  - "Telegram forum Topics cannot be enabled via Bot API — ensure_market_topic() self-heals only after the manual app step; a spec-gap on this clause is human-gated and should carry an open board request, not another dispatch"
  - "daily_loop tracks post to TG ONLY on alert_fire (material deviation change) — a quiet-day 'no chabagold line' is correct noise-policy behavior, not a missing thread reply"
  - "The /publish telegram sink posts to the :8919 devnest relay (chat -1003998821809), NOT ChabaGold — don't count it as a duplicate market post when auditing the consolidated surface"
