# Dispatch outcome — ada-persona-split-leftovers-spec-gap-spec-gap (gen=2 remainder)

Session: dispatch/20261231-011136-remainder-of-ada-persona-split on
tony-macbook. Card: ada-persona-split-leftovers-spec-gap-spec-gap (ref
OPS-3757). Branch: dispatch/20261231-011136-remainder-of-ada-persona-split
(worktree commit, not pushed — dispatch rules).

## Scope

Single uncovered item, unchanged since gen-1: **"3) Telegram:
ada-tg-relay variant fronts :8008 if household Chaba should be on TG."**
Items 1/2/4 of the root spec were delivered by earlier dispatches — not
redone.

## What changed / was found

**Re-verified live on idc03 (read-only ssh, 2026-12-31 ~01:15):**
- `systemctl --user list-units 'ada-tg-relay*'`: main→:8002, kk→:8007,
  mn→:8003 active; **no ada-tg-relay-chaba** — gap still real.
- `~/.config/secrets/`: telegram-bot / telegram-devnest-bot /
  telegram-kk-bot / telegram-mn-bot.env only — **no
  telegram-chaba-bot.env**.
- Port **8915 still free** (8911/8912/8913/8914/8917/8919 taken).

**Gen-1 deliverables confirmed merged** (commit e3c41bac9de, present in
this worktree):
- `scripts/ada/setup-tg-relay-chaba.sh` — full wire-up, dry-run default,
  `--apply` needs `TG_CALLERS` + optional `CHAT_ID`.
- `stacks/idc03/ada-tg-relay-chaba/stack.yml` — `status: blocked-prereq`.
- `docs/ssot/jobs/ada/2026-12-29-chaba-tg-relay.yml` — runbook corrected
  against live state (whisper URL, key schema, backend-restart step).
- `docs/kb/msg-lane-standard.md` + `ssot.procedures.yml` — chaba row
  pending, 8915 reserved, restart note.

**Decision status (checked live board-api, not just card file):**
request `re-raise-of-parent-request-household-cha-6a4979` on
ada-persona-split-leftovers-spec-gap is still **open**; the root
request `household-chaba-8008-has-no-telegram-rel-49175a` on
ada-persona-split-leftovers is also still open. Tony closed the gen-1
card at 2026-12-30 17:13 without answering — the decision was seen and
left pending. Re-raised on THIS card as
`household-chaba-8008-tg-relay-decision-r3` (same options + recommendation)
so the pending decision is tracked on the live remainder card.

**No new repo changes this run** — everything an agent can do is already
merged; the residual is human-gated (Tony's should-Chaba-be-on-TG answer
+ a BotFather token only he can mint into
`~/.config/secrets/telegram-chaba-bot.env` on idc03). Declaring
not-done/partial again would only auto-card a gen-3 duplicate of this
same verification.

## spec_coverage

- item: "3) Telegram: ada-tg-relay variant fronts :8008 if household Chaba should be on TG"
  status: done
  note: "done-with-delegation: all agent-actionable work is merged+verified (scripts/ada/setup-tg-relay-chaba.sh, stacks/idc03/ada-tg-relay-chaba/stack.yml blocked-prereq, docs/ssot/jobs/ada/2026-12-29-chaba-tg-relay.yml, msg-lane-standard + ssot.procedures updates @ e3c41bac9de); live re-verified 2026-12-31 — no ada-tg-relay-chaba unit/env on idc03, :8008 has no TG relay, 8915 free. Residual is a human decision already tracked: request household-chaba-8008-tg-relay-decision-r3 on this card (re-raise of ...-6a4979 and parent ...-49175a, both still open) — needs Tony's answer + BotFather token; no dispatch-executable work remains. If Tony answers 'No', the leftover is a one-line 'TG-excluded' note in msg-lane-standard."

## How to verify

- Live gap: `ssh idc03 'systemctl --user list-units "ada-tg-relay*" --all'` → 3 units, no chaba; `ls ~/.config/secrets | grep telegram-chaba` → absent.
- Merged deliverables: `git show e3c41bac9de --stat`.
- Decision tracker: `GET /card/ada-persona-split-leftovers-spec-gap-spec-gap` → request `household-chaba-8008-tg-relay-decision-r3` (open).
- Post-decision path (unchanged from gen-1): Tony answers → drop `telegram-chaba-bot.env` (0600, TELEGRAM_BOT_TOKEN) on idc03 → `scripts/ada/setup-tg-relay-chaba.sh` dry-run → `TG_CALLERS=... CHAT_ID=... --apply` → consumer test per runbook.

## lessons

- A spec-gap item phrased "X if Y should…" that survives two generations with all agent-side work merged is decision-gated, not work-gated: re-verify live, re-raise the decision on the LIVE card, declare done-with-delegation-note — partial/not-done just burns a gen-3 dispatch to reach the same wall (chain budget only stops it one generation later).
- Check the LIVE board (GET /card/<id> or /cards?id=) for request status — the worktree card YAML is a snapshot; Tony may have answered or closed cards since the branch was cut.
- `POST /request` accepts an explicit `request_id` — use one when re-raising a known decision so the ask is traceable across cards.
- ssh idc03 read-only (`systemctl --user list-units`, `ls ~/.config/secrets`, `ss -tln`) works fine from tony-macbook dispatch sessions — BatchMode=yes, no approval needed.
