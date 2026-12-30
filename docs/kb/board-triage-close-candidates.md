---
category: operations
---

# Board triage — close-candidate report (read-only)

`scripts/board/triage_close_candidates.py` scores kanban cards for
"probably safe to close" and prints a markdown table (id, title, score,
signals, evidence, proposed close command) plus optional JSON. It is
**read-only** — the only board calls are `board-cli get` (GET /cards);
it never mutates a card. Every row is a *candidate for human
confirmation*, not an auto-close.

Card: `triage-close-candidate-report` (KNB-3613).

## Usage

```bash
# backlog candidates (default column)
python3 scripts/board/triage_close_candidates.py --column backlog

# any column / whole board (done cards are dropped — they need no close)
python3 scripts/board/triage_close_candidates.py --column any

# machine output / file output for scheduling
python3 scripts/board/triage_close_candidates.py --column backlog \
    --out reports/triage-close-candidates.md \
    --json-out reports/triage-close-candidates.json

# score a saved dump instead of fetching (envelope or bare list)
board-cli get --column backlog --limit 1000 > /tmp/board.json
python3 scripts/board/triage_close_candidates.py --input /tmp/board.json
cat /tmp/board.json | python3 scripts/board/triage_close_candidates.py --stdin
```

Knobs: `--min-score N` (default 3), `--limit N` (per-column fetch cap,
board-api max 1000), `--show-all` (every scored row, not just candidates),
`--max-lookups N` (cap on lazy `board-cli get <id>` tracker/spec-gap
lookups, default 80). `BOARD_API`/`BOARD_CLI` env overrides work as in
board-cli; from non-idc03 hosts the tailnet fallback applies
automatically.

## What it looks for

Positive signals: `action.status`/`result` done-ish while the card sits
outside `done`; `action.verified=true`; comms carrying resolution
evidence (delivered/merged/landed/implemented/fixed/all clear/
fp=cleared/verified/closed by/...) with **no blocker comm after the
last positive one**; only CI/mail/stamp/defer noise after the
deliverable; duplicate/rollout/superseded comms pointing at a live or
closed tracker card; `*-spec-gap` remainders superseded by a newer gen
or whose parent card is closed.

Negative filters: active `action.status` (queued/running/starting/… —
excluded outright), recent failed run without a superseding fix, open
`requests[]`/`ask` (owner decision / human gate), `awaiting_action`,
explicit open next work ("Next: …", "keep open", "remaining",
"follow-up"), and `moved done -> backlog`/reopen comms after the last
positive evidence (owner override — heavy penalty).

Comms are classified per-message as noise → blocker → info → positive →
neutral, so creation-time "possible duplicate/overlap" hints, schema
stamps, host `defers:` lines and CI-failure mail never count as
evidence, and a "ready/needs-*" triage verdict counts as a blocker.

## Scheduling as report-only

The script has no side effects, so any scheduler works. Options:

- **systemd user timer** on any job host (example, not installed — add
  to `ssot.jobs.yml` if promoted):

  ```ini
  # ~/.config/systemd/user/triage-close-candidates.timer
  [Timer]
  OnCalendar=*-*-* 08:00:00
  Persistent=true
  [Install]
  WantedBy=timers.target
  ```

  ```ini
  # ~/.config/systemd/user/triage-close-candidates.service
  [Service]
  Type=oneshot
  WorkingDirectory=%h/CascadeProjects/chaba
  ExecStart=/usr/bin/python3 scripts/board/triage_close_candidates.py \
      --column backlog --min-score 3 \
      --out reports/triage-close-candidates.md \
      --json-out reports/triage-close-candidates.json
  ```

- **cron**: `7 8 * * * cd ~/CascadeProjects/chaba && python3
  scripts/board/triage_close_candidates.py --column backlog --out
  reports/triage-close-candidates.md`

- **manual sweep aid**: run it during board triage/sweeps; the proposed
  close column is copy-pasteable
  (`board-cli.py action <id> close`, add `--from <name>` to sign).

Read-door note: the primary fetch is one column-scoped `/cards` call;
tracker/spec-gap lookups are lazy per-id `/cards?id=` reads (narrow,
cached, capped) — see `board-api-read-door.md`.
