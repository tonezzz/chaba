# Dispatch outcome — ops-ada-chabagold-lane (2026-12-19, mn01)

## Task
Tony ask 2026-12-15: ada persona responds in the ChabaGold TG group
(chat_id -5509945331); supersedes tg-channels-control-surface open
decision 3 (was broadcast-only). Scope expanded same day to the whole
trade system incl. development.

## What was found (verified live, not from memory)

- The lane was already half-built before this dispatch:
  - `@ChabaClawBot` (the ada-tg-relay bot, idc03, webhook mode :8911)
    **is a member** of ChabaGold — `getChat -5509945331` ok,
    `getChatMemberCount`=3 (Tony 8960073266 creator/admin + the two
    bots). Tony's manual BotFather step was already done.
  - idc03 `~/.config/secrets/telegram-bot.env` already had
    `TELEGRAM_ALLOWED_CHAT_IDS=8960073266,-5410424865,-5509945331`
    (the 2026-12-15 env-key-set run in card comms) and
    `TELEGRAM_USER_CALLERS=8960073266:user-tonezzzz` — the only human
    in the group maps to the admin tony persona (full tool profile:
    kanban/devin/docs/cms/web_search — covers the expanded trade-system
    scope with no new infra, per the card's design note).
  - `getWebhookInfo` healthy: pending_update_count=0.
- The gap: `TG_GROUP_MENTION_ONLY_CHATS` was unset — the lane would
  have answered *every* group message the bot can see, including
  @ChabaGoldBot's 30-min market reports if BotFather privacy mode is
  ever off (unmapped sender → hourly "Not authorized" refusal spam).

## What changed

Live (idc03, via `scripts/ansible-run.sh playbooks/env-key-set.yml
--limit idc03`, card_id gate + timestamped backup, rc=0):
- `TG_GROUP_MENTION_ONLY_CHATS=-5509945331` added to
  `~/.config/secrets/telegram-bot.env`; `ada-tg-relay.service`
  restarted (active, journal shows @ChabaClawBot up on :8911).

Repo (this worktree, commit c3559a52fec on dispatch branch):
- `ansible/inventory/host_vars/idc03/secrets-config.yml` — telegram-bot.env
  now declares the full allowed-chat list + the mention gate, so a
  secrets-converge run cannot revert the env-key-set delta.
- `docs/ssot/infrastructure/ssot.comms-digest.yml`,
  `ssot.system-map.yml`, `docs/kb/msg-lane-standard.md` — lane maps
  list ChabaGold as a mention-gated ada inbound chat.
- `docs/ssot/jobs/ada/2026-12-19-chabagold-inbound-lane.yml` — job trail
  with verification + followups.

MDDB (not repo): appended a Resolution section to
`ada-cms-pages/tg-channels-control-surface` recording decision 3 as
superseded, meta `updated`/`last_verified` bumped.

## How the lane behaves now

In ChabaGold the bot answers only when addressed: `@ChabaClawBot ...`,
a reply to a bot message, or the `chaba ` trigger prefix
(TG_PERSONA_NAME default). Each addressed turn opens a
(chat_id, sender_id)-keyed session as `user-tonezzzz` — same persona
as Tony's DM/ada-ha group. Unaddressed mail (incl. gold-bot report
posts) is dropped at the mention gate before any session work.

## Verify

- `ssh idc03 'grep TG_GROUP ~/.config/secrets/telegram-bot.env'` →
  `TG_GROUP_MENTION_ONLY_CHATS=-5509945331`.
- Smoke (needs Tony): post `@ChabaClawBot what is the gold forecast
  today` or `chaba <question>` in ChabaGold → threaded persona reply.
  `journalctl --user -u ada-tg-relay` on idc03 shows `mention-gate
  skip` for unaddressed mail.

## Notes / followups

- No end-to-end round-trip verified — requires a human message in the
  group; everything upstream of that (membership, allowlist, caller
  map, webhook, unit env, code path) is verified.
- If Tony later disables BotFather privacy mode, the app-layer
  mention gate already covers it — no further change needed.
- A trimmed trading-only persona would be new infra; the card's
  "no new infra" design rides the existing tony profile instead.

lessons:
- Card `note:`/`comms` text can be truncated at write time — the
  "STEPS: 2. Config" tail was lost; verify live state + git/MDDB
  history instead of trusting the spec text alone.
- env-key-set live deltas on declared secrets slots drift from
  ansible secrets-config — always codify the same keys in
  host_vars/<host>/secrets-config.yml in the same dispatch or
  secrets-converge reverts them.
- ada-tg-relay group lanes need three env legs, not one: chat in
  TELEGRAM_ALLOWED_CHAT_IDS, sender uid→key in TELEGRAM_USER_CALLERS,
  and TG_GROUP_MENTION_ONLY_CHATS for any chat with broadcast bots —
  without the gate, other bots' posts become refusal-spam or billed
  turns.
- getChat/getChatMemberCount/getChatAdministrators via the bot token
  (server-side, token never printed) verifies group membership and
  membership roster without any user action.
