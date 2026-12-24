# Dispatch outcome — OPS-2409 auto-promotion delta

Card: vi-paper-promotion-review-delta-auto-pro-819572
Commit: c454292078f on dispatch/20261214-153229-ops-2409-merged-d776b04b-imple

## What changed

`scripts/vi-paper.py` only (plus one SSOT job doc). PROMO_* criteria
values untouched — only the action on a fired bar changed.

1. **AUTO-PROMOTE** — `apply_promotion_decisions()` runs at the TOP of
   `refresh`, on completed history (periods through last refresh), so a
   fired bar is live for THAT refresh's selection. Best qualifier by
   risk-adjusted return (Sharpe desc, `cum_gap_pp` tiebreak) becomes
   `ledger['live_variant']`; multiple qualifiers → top one only. The
   post-append `promotion_review()` still runs for the report but is
   display-only. Retire flags moved to the same top-of-run decision —
   drop refresh unchanged vs the old post-append flagging.
2. **KILL-SWITCH** — `VI_AUTO_PROMOTE=0` env (constant `AUTO_PROMOTE`)
   → recommend-only, pre-delta behaviour. Verified: no switch, retire
   still mechanical.
3. **ROLLBACK** — `python3 scripts/vi-paper.py selector v1` clears the
   override AND adds the reverted variant to `ledger['auto_suppress']`
   (won't silently re-promote). `selector` shows state; `selector <vid>`
   pins manually. `LIVE_VARIANT_ID="v1"` is the built-in constant;
   retired overrides fall back to v1. All variants keep mark-only shadow
   tracking regardless. Revert command is in every notice.
4. **NOTIFY** — on promotion/retirement events only:
   (a) Telegram via `experiments/gold-thb-usd-causality/live/tg_send.py`
   (gold-bot direct → ssh-idc03 relay :8919/thread 287 fallback),
   plain-language text with variant, numbers vs live, effective date,
   rollback command;
   (b) card comms on OPS-2409 + DEV-2230 via board-api `/comment`
   (tailnet URL, loopback fallback, never crashes refresh);
   (c) `## Promotion event` section in `docs/reports/vi-paper-<date>.md`
   + EVENT line in the narrative. Non-events send nothing.
5. **DONE-WHEN dry-run** — `python3 scripts/vi-paper.py --promo-test`
   pushes synthetic promote+retire events through the real pipeline.
   Verified live 2026-12-14: Telegram relay ok (message_id 441, ChabaGold
   thread 287), OPS-2409 + DEV-2230 comms ok, section rendered to
   `data/vi-paper/vi-paper-promo-dryrun-2026-12-14.md` (gitignored).
   No ledger/report writes, no real promotion.

Unit-level verification (synthetic ledger): 2 qualifiers → only
top-by-Sharpe promoted; retire flagged; second run idempotent (no
duplicate events/notifications); `VI_AUTO_PROMOTE=0` → no switch;
retired override → falls back to v1.

Trail doc: `docs/ssot/jobs/trading/2026-12-14-vi-paper-auto-promotion.yml`
(supersedes the human-gate note in `2026-12-14-vi-paper-promotion-review.yml`).

## How to verify

- `python3 scripts/vi-paper.py --promo-test` (re-runs the 3-channel
  dry-run; sends labeled `[DRY-RUN]` Telegram + card comms).
- `python3 scripts/vi-paper.py selector` — show effective selector.
- Next quarterly refresh: if a variant meets the bar, the .md gains a
  `## Promotion event` section and OPS-2409/DEV-2230 + ChabaGold get
  notified; `ledger['live_variant']` + `promotion_log` record it.

## Notes / caveats

- "Best by risk-adjusted return" implemented as Sharpe desc →
  cum_gap_pp tiebreak (the only risk-adjusted fields the review emits).
- While a variant is live, the review compares all variants against the
  CURRENT live book (was implicitly v1) — "ahead of live" follows
  whatever is live; the promoted variant can't re-qualify against
  itself (gap ≈ 0).
- A variant crossing a bar only due to the current refresh's marks is
  flagged + notified at the NEXT refresh top (decision uses completed
  history) — same effective timing as the old retire flagging.
- Job-host note: vi-paper-refresh runs on tony-dell; rollback command
  must run in `~/CascadeProjects/chaba` there.

lessons:
- promotion_review() is a pure ledger read — running it at refresh top (before scoring) lets a fired bar take effect in the same refresh's selection without reordering the mark-to-market math.
- board-api /comment resolves card refs (OPS-2409, DEV-2230) via the id/ref scan — notification code can post by ref, not just filename slug.
- tg_send.send_gold_bot returns None when creds are absent; the relay fallback (ssh idc03 :8919) is what actually fired from this host — check `via` in the result, not just ok.
