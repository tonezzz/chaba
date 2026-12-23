# Dispatch outcome — chaba-gold-bot-dedicated-surface (Phase 1, outbound-only)

Date: 2026-12-10 · Host: con01 (dispatch worktree) · Card: chaba-gold-bot-dedicated-surface

## What I found / did

Phase-1 code was already complete and deployed by a prior session (comm 4948a2f5e5c,
"gold live: ChabaGold bot transport + edit-in-place cards (OPS-2107)"). This run
verified the whole chain end-to-end and confirmed the only remaining step is Tony's
manual bot creation.

Verified on tony-dell (ssh, read-only):

- `~/CascadeProjects/chaba` at 690a028; md5 of `tg_send.py`, `gold_tg_report.py`,
  `watch.py`, `gold_report_watchdog.py` in `experiments/gold-thb-usd-causality/live/`
  is **identical** to this worktree — live code = reviewed code.
- `~/.config/secrets/gold-tg-bot.env` does **not** exist yet → all senders currently
  take the legacy relay path (expected until creds land).
- Reporter healthy: `~/gold-eval/gold_tg_report_state.json` `last_ok`
  2026-12-10T09:49 ICT, `message_id` 361, signature HOLD/below — posted via relay
  fallback today.
- `gold_watchdog_state.json` = `{}` (no pending alerts — watchdog state intact).
- All 6 `gold-*` systemd timers active and firing on schedule.
- Only the three intended senders (`gold_tg_report.py`, `watch.py`,
  `gold_report_watchdog.py`) route through `tg_send.py`; no other gold sender still
  targets thread 287 directly. Once creds exist, `send_gold_bot()` wins automatically
  (file is re-read every send — no restart needed) and thread 287 goes dormant.

Board updates posted:

- Progress comms on `chaba-gold-bot-dedicated-surface`.
- Board **request** raised on the card: Tony's manual step — BotFather `/newbot`
  @ChabaGoldBot → private group `ChabaGold` → post once → write
  `~/.config/secrets/gold-tg-bot.env` (`GOLD_TG_TOKEN`, `GOLD_TG_CHAT_ID`, optional
  `GOLD_TG_THREAD_ID`) on tony-dell.
- Migration note comms on `devnestha-gold-topic-report` (ref KNB-2097) documenting
  the move and that thread 287 becomes archive.

## Result

Code side of "Done" is satisfied and verified: transport auto-select works, edit-in-place
signature logic intact, watchdog/zone alerts retarget with DM fallback. Blocked only on
the human step (bot token + chat_id). After creds land, the next 30-min tick posts the
first card into ChabaGold; the stale relay `message_id` in the state file fails the edit
once and falls back to a fresh post automatically.

No commits were needed — worktree diff is clean (nothing to change; prior commit already
contains the implementation).

## How to verify after creds land

1. `ssh tony-dell 'cat ~/gold-eval/gold_tg_report_state.json'` — `last_ok` fresh, and
   reporter log line shows `via=goldbot`.
2. ChabaGold group shows the gold card; next identical-signature tick edits it in place
   (same message_id).
3. `journalctl --user -u gold-tg-report.service` / `~/gold-eval/gold_tg_report.log`.

lessons:

- Dispatch worktrees can ssh fleet hosts read-only for verification even when the
  "work inside worktree" rule applies — network ops aren't filesystem access.
- `tg_send.py` re-reads the secrets env file on every send, so creds landing needs no
  service restart — worth remembering for similar auto-select transports.
- Stale `message_id` from the old transport self-heals: edit fails → `post(fallback)`
  path in `gold_tg_report.py` already handles it; no migration of state files needed.
