# Dispatch outcome — ada-persona-split-leftovers-spec-gap (gen=1 remainder)

Session: dispatch/20261230-134202-remainder-of-ada-persona-split on con01.
Card: ada-persona-split-leftovers-spec-gap (ref OPS-3680). Branch:
dispatch/20261230-134202-remainder-of-ada-persona-split (worktree commit,
not pushed — dispatch rules).

## Scope

Single uncovered item from parent ada-persona-split-leftovers (done
2026-12-30): **"3) Telegram: ada-tg-relay variant fronts :8008 if
household Chaba should be on TG."** Items 1/2/4 were already delivered by
dispatch 25691229-230139 — not redone.

## What changed / was found

**Verified live on idc03 (read-only ssh, 2026-12-30 ~13:45):**
- `systemctl --user list-units 'ada-tg-relay*'`: main→:8002, kk→:8007,
  mn→:8003 active; **no ada-tg-relay-chaba** — the gap is real.
- `~/.config/secrets/telegram-chaba-bot.env` MISSING; `ada-chaba.env` has
  no `ADA_TG_SEND_URL`; port **8915 free** (8911/8912/8913/8914/8917/8919
  taken).
- `ada-ha-chaba-keys.json` exists with user-tonezzzz/user-kk/user-nhong
  (LINE caller pool); kk-ha/keys.json shows the tg-* entry schema
  ({key, device:null, issued ISO, approved:true, apps:[voice,chat],
  ha_person, note}).
- `ada-chaba.service` loads flat `ada-chaba.env` +
  `notebooklm-rest-api.env` (no chaba-ha lane store); unit env-file set
  for the relay mirrors that.

**Decision status:** the parent board request
`household-chaba-8008-has-no-telegram-rel-49175a` is still **open** —
Tony closed the parent card without answering. Re-raised the same
question (same options + recommendation) on THIS card as
`re-raise-of-parent-request-household-cha-6a4979` so the pending decision
is tracked where the remainder work lives.

**Staged deliverables (this branch):**
- `scripts/ada/setup-tg-relay-chaba.sh` — NEW. Runs on idc03; dry-run by
  default, `--apply` needs `TG_CALLERS="<uid>:tg-name,..."` (+optional
  `CHAT_ID=`). Does every agent-side step verified against live formats:
  env-file managed-var merge (preserves token/extras), getUpdates
  discovery (non-consuming), tg-* key mint via `POST :8008/api/auth/keys`
  (admin from `ADA_API_KEYS`), unit + isolation.conf drop-in, idempotent
  `ADA_TG_SEND_URL` into ada-chaba.env, enable + **ada-chaba.service
  restart** (env read at process start — the step the old runbook
  missed), live verify. Embedded python blocks tested locally.
- `docs/ssot/jobs/ada/2026-12-29-chaba-tg-relay.yml` — corrected with
  verified-live facts: `TG_WHISPER_URL` was stale
  (`100.72.146.39:8914` → live kk/mn use
  `http://127.0.0.1:8914/v1/audio/transcriptions`), added
  `TG_WEBHOOK_PATH`/`TG_REPLY_TAG`, key schema + mint path, the missing
  backend-restart step, script pointer, tracking card updated to this
  spec-gap card.
- `stacks/idc03/ada-tg-relay-chaba/stack.yml` — NEW, `status:
  blocked-prereq` (claw-channel precedent) with verify/secrets/requires.
- `docs/kb/msg-lane-standard.md` — chaba row added to lane table
  (state: pending), 891x allocation reserves 8915, checklist fixes:
  stale `tony-omen:8790` whisper URL → ada-stt :8914 loopback, added the
  backend-restart note for `ADA_TG_SEND_URL`.
- `docs/ssot/ssot.procedures.yml` — `tg-lane-setup` trigger updated:
  8915 reserved, whisper URL corrected to verified-live value, restart
  note added.

**Deliberately NOT done (would create declared-but-not-real drift):**
ansible `secrets_slots`/`secrets-config.yml` entries for
telegram-chaba-bot.env and `ada-tg-relay-chaba.service` consumers — kept
as documented post-deploy steps in the runbook/script output; ssot.jobs
yml unit declaration — same reason (jobs-render-drift fails on
installed-vs-declared mismatch).

## spec_coverage

- item: "3) Telegram: ada-tg-relay variant fronts :8008 if household Chaba should be on TG"
  status: partial
  note: "conditional unmet — 'should Chaba be on TG' is Tony's open decision (request re-raise-of-parent-request-household-cha-6a4979 on this card; BotFather token is a manual step). Everything agent-side is staged+verified: setup-tg-relay-chaba.sh does the full wire-up in one --apply once the token lands; runbook corrected against live idc03 state; stack manifest blocked-prereq. No relay fronts :8008 yet — honest partial, request blocks close."

## How to verify

- Repo: `git show` this branch — script `bash -n` clean, env-merge +
  getUpdates parsers exercised locally; all YAML parses.
- Live gap confirmed: `ssh idc03 'systemctl --user list-units "ada-tg-relay*" --all'` → 3 units, no chaba.
- Post-decision path: Tony answers request → drop
  `~/.config/secrets/telegram-chaba-bot.env` (0600, TELEGRAM_BOT_TOKEN) on
  idc03 → `scripts/ada/setup-tg-relay-chaba.sh` (dry-run) →
  `TG_CALLERS=... CHAT_ID=... --apply` → consumer test per runbook.

## lessons

- Spec-gap items phrased "X if Y should…" are decision-gated: the right
  deliverable is staged automation + the decision re-raised on the LIVE
  card (parent was `done`; its open request was orphaned there).
- The 2026-12-29 runbook had a stale TG_WHISPER_URL (con01 tailnet) —
  live kk/mn envs use loopback `127.0.0.1:8914/v1/audio/transcriptions`;
  always re-verify env values against the live file, not the doc that
  described them.
- The runbook also missed that `ADA_TG_SEND_URL` needs a lane-backend
  RESTART (env read at process start) — OPS-0744's own outcome recorded
  the restart; checklist docs (msg-lane-standard, tg-lane-setup) now say
  it explicitly.
- `getUpdates` without `offset` does not consume pending updates — safe
  for bot chat/user discovery before the relay starts polling.
- chaba lane (:8008) has no `chaba-ha/` lane-store dir — it still uses
  flat `ada-chaba.env` + `ada-ha-chaba-keys.json`; relay unit env files
  must mirror `ada-chaba.service`'s own EnvironmentFile set.
