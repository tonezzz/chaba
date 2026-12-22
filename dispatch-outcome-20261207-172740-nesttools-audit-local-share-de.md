# Dispatch outcome — devin-sessions-db-prune (20261207-172740, con01)

Card: `devin-sessions-db-prune` — AUD-1944 finding #5. Question: does Devin
CLI have a prune/vacuum command for the 6.0-6.6G `~/.local/share/devin/cli/sessions.db`
on tony-dell + tony-macbook; else sqlite VACUUM during idle + retention policy,
backup before vacuum (DB is live).

## Answer

**No native command.** Devin CLI 3000.16.16 docs expose only `/rm-session`
(interactive, single session), `devin plugins prune` (unrelated), and
`devin uninstall --clean`. The sqlite path was correct — but every existing
mechanism was starved or dead-gated (details below).

## Live census (read-only probes, both hosts)

| host | file | freelist | real data | sessions | auto_vacuum |
|---|---|---|---|---|---|
| tony-dell | 5.7G | **~4.2G free pages** | ~1.5G (msg_nodes 660MiB, tool_call_state 648MiB, FTS 353MiB) | 387 | 0 (none) |
| tony-macbook | 6.7G | 0 | **6.1G message_nodes** / 449k rows; tool_call_state only 557MiB | 293 | 1 (FULL) |

Macbook's bloat is real row data in `message_nodes` — 5.75GiB of it in
interactive sessions (top single session 1.75GiB); dispatch-era rows are
only 9MiB (Sunday's prune already removed them). Dell's bloat is mostly
free pages left by Sunday's deletes — a single VACUUM reclaims ~4.2G.

## Root cause (why it never shrank)

- `session-prune.py` deletes rows weekly but its guarded vacuum logged
  "skipped (devin/db still open)" **every run** — the gate needs zero
  devin-desktop/devin-acp processes + zero fuser, and the desktop's acp
  agent trio holds sessions.db ~24/7 on both hosts (verified via fuser).
- `devin-cleanup.py` (the only all-sessions >7d pruner) was **dead code
  fleet-wide**: `condition_path: '!code.lock'` on dell+omen (lock exists
  whenever desktop runs), and on macbook the hand unit had the same
  condition AND exec'd a GNU-only shell script (no sqlite3/fuser/stat on
  macOS — would fail instantly anyway).
- Dell's one coincidental run (Sun 18:09) was SIGTERM-killed at 11min /
  3.7G RSS — single giant-transaction delete+vacuum, likely earlyoom.
- `disk-remediate.yml` had a VACUUM handler but only under disk pressure,
  same never-true fuser gate, and **no backup** (card requires one).
- `devin-vacuum-when-closed.sh` exists only host-locally, scheduled nowhere.

## What changed (commit 005734dfee2 on dispatch branch)

- `scripts/devin/session-prune.py`: new `--vacuum-only` mode — patient
  idle-window waiter that runs the guarded backup+vacuum.
- `ssot.jobs.yml`: new `devin-vacuum-idle` job (4x/day, 5.5h wait each,
  ~22h/day coverage) on tony_dell, tony-macbook, tony_omen; removed the
  dead `code.lock` condition from `devin-cleanup` on dell+omen; codified
  macbook's hand-installed `devin-session-prune`/`devin-session-hide`/
  `devin-cleanup` (was drift; cleanup now execs the python script, not
  the GNU-only shell one).
- `scripts/devin/devin-cleanup.py`: removed lock abort; deletes all five
  child tables (was 3 — orphaned rows); chunked commits (25/commit,
  busy_timeout 30s) so kills resume; VACUUM now best-effort.
- `ansible/playbooks/disk-remediate.yml`: consistent sqlite `.backup()`
  to `sessions.db.pre-vacuum` immediately before VACUUM; timeout 900→1800.
- Regenerated `systemd/generated/` units; `render-jobs.py --check` OK
  (402 jobs, 8 hosts). Job doc:
  `docs/ssot/jobs/infrastructure/2026-12-07-devin-sessions-db-prune-audit.yml`.

## Verified

- `render-jobs.py --check` → OK; rendered units inspected (TimeoutStartSec
  28800, OnCalendar correct, ConditionPathExists gone from cleanup units).
- `session-prune.py --vacuum-only --vacuum-wait 20 --json` on con01 →
  waits, skips cleanly while devin acp holds the db, rc=0.
- `devin-cleanup.py` exercised on a synthetic db → chunked deletes across
  all child tables, keep-latest guard, vacuum, rc=0.
- py_compile + YAML parse clean on all touched files.

## Expected after merge + next render/install

- **macbook**: Sunday devin-cleanup deletes ~262 old sessions (~5.5G of
  message_nodes); `auto_vacuum=FULL` shrinks the file on commit — expect
  ~6.7G → ~1-2G without needing an idle window.
- **dell**: deletes free rows into the existing 4.2G freelist (stops
  growth immediately); first devin-vacuum-idle idle hit compacts
  5.7G → ~1.5G.
- If no host ever idles, vacuum never runs — same as today, no
  regression; deletes alone cap growth via freelist reuse.

## Caveats / follow-ups (in job doc `residual:`)

- macOS lacks `fuser` — the pgrep probe is the real gate there; verify
  first live devin-vacuum-idle run on macbook.
- Census history now hard-bounded at 7d (devin-cleanup deletes
  tool_call_state too) — pre-existing declared policy, flagged for Tony.
- Macbook still missing codified `devin-dispatch-watch`/`devin-dispatch-prune`
  (live, hand-installed) — next timer-catalog pass.
- `message_search*` FTS shadows aren't cleaned by either prune path
  (pre-existing, shared with session-prune.py).

## Lessons

- `VACUUM`-starvation pattern: gates written as "no devin process" are
  dead code on hosts with 24/7 desktop acp agents — check fuser/pgrep
  reality before assuming an idle window exists.
- `systemctl show` `ConditionPathExists=!path` + desktop lock files =
  silently-dead weekly jobs; journal "skipped, unmet condition" is the
  tell.
- macOS devin hosts can't run the GNU-flavored shell maintenance scripts
  (sqlite3/fuser/stat) — python-sqlite3 implementations are the portable
  path.
- `auto_vacuum=FULL` (macbook) makes deletes self-compacting; check
  `PRAGMA auto_vacuum` before assuming every host needs explicit VACUUM.
- dbstat + `PRAGMA freelist_count` distinguish "needs deletes" from
  "needs vacuum" in seconds — run both before prescribing.
