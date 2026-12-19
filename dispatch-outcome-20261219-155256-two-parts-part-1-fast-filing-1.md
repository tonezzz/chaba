# Dispatch outcome — netdata-mail-digest-lane (attempt 3, verify run)

Card: `docs/ssot/kanban/cards/netdata-mail-digest-lane.yml`
Session: `dispatch-wt-20261219-155256-two-parts-part-1-fast-filing-1` (idc02)

## Result: no-op — work already landed and live-verified

This retry found **zero commits needed**. Timeline from card comms:

- Attempt 1 (idc02, commit `adef0b8`) implemented BOTH parts and
  live-verified them on idc03 (see
  `dispatch-outcome-20261219-125949-two-parts-part-1-fast-filing-1.md`,
  now on master).
- Attempt 2 (tony-dell) resolved the `ssot.jobs.yml` merge conflict by
  hand; merge `0d4415521ff` / auto-merge `af5ae041` landed on
  `origin/master` at 15:16.
- This worktree's HEAD contains `af5ae041` as ancestor;
  `git diff origin/master` is empty, `git status` clean,
  `git log origin/master..HEAD` empty.

## Re-verification performed this session (live, idc03 via ssh)

- `gmail-netdata-digest.timer`: **enabled + active**, next fire
  Sun 2026-12-20 06:48:28 +07. `ConditionPathExists` now passes — the
  exec checkout synced `scripts/ops/gmail-netdata-digest.py` at 15:18
  (post-merge `chaba-repo-sync`).
- `~/.local/state/gmail-netdata-digest/state.json` intact:
  `pending: 0`, 8 daily buckets, `last_sent: [day]`, channel tracking
  `day|2026-12-19` — state survives restarts as specced.
- Gmail ground truth (gmail.py `api`, not `resultSizeEstimate` alone):
  - `in:inbox from:netdata.cloud` = **0** — a straggler that arrived
    15:43:40 was filed by the 15:57:58 watch tick ("3 netdata filed").
    Fast lane works end-to-end: 15-min watch belt + 1d SHORT_FUSE +
    hourly archive ⇒ <24h guaranteed.
  - `label:Label_167` (Archive/Monitoring/Netdata) = 0 live msgs.
  - TRASH holds the digested mail carrying `Label_167` +
    `Netdata/Digested-day` (`Label_168`) markers — batchModify trash
    verified.
- `gmail-mail-watch` journal: netdata fast-file firing every tick
  ("6 netdata filed" 15:28, "2 netdata filed" 15:43, "3 netdata filed"
  15:58), rc=0 each run.
- Both scripts `py_compile` clean in this worktree; `ssot.jobs.yml`
  carries the `gmail-netdata-digest` job (idc03, `*-*-* 06:45`,
  emit_run, BOARD_NOTIFY_CHANNEL=tg) and master's conventions block —
  the hand-merged union is correct.
- Tomorrow is Sunday ⇒ the first scheduled 06:45 fire will emit BOTH
  the day digest and the week rollup (weekday-gated in-script per
  spec). First-run rc evidence lands tomorrow morning.

## Done-when status

- netdata.cloud mail leaves inbox <24h — **verified live** (0 in inbox;
  observed filing across three consecutive watch ticks).
- Day digest email+TG next morning — attempt 1 verified both channels
  sent on the manual run; first scheduled fire tomorrow 06:48.
- Processed raw mail in Trash — **verified** (1146 msgs, markers
  applied, 30-day recovery window).
- State survives restarts — **verified** (state.json + flock +
  `~/.config/gmail-netdata-digest.off` off-switch in the script).

## Follow-ups already carded

- `gmail-netdata-hygiene` (hand-installed uncataloged hourly timer on
  idc03) → covered by backlog card `ansible-declare-session-ops-changes`
  (declares its script+units in ansible). No new card needed.
- `spec_verified` stamp requested by the schema gate at 12:08 — the
  spec's infra references are now all verified live (this run); left
  for the board-api field path rather than hand-editing card YAML.

lessons:
- resultSizeEstimate lies (returned 201 for every query incl. empty sets) — verify Gmail counts by listing ids and reading labelIds on the messages themselves.
- Gmail `label:` search excludes trashed mail — a label showing 0 can still have hundreds of TRASHed members; check `in:trash` explicitly.
- This card's real remaining gate was merge, not code — retries after a landed merge should verify live state and finish as no-op rather than re-implementing.
- The 15-min gmail-mail-watch belt made end-to-end inbox->label proof observable within one tick of a straggler arriving — cheap consumer-surface check via ssh+journalctl.
