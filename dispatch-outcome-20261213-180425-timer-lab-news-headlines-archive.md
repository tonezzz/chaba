# Dispatch outcome — timer-alert-tony-dell-lab-news-headlines-archive

## Task
`lab-news-headlines-archive.timer` on `tony-dell` was reported disabled by
timer-sentinel / audit census; card asked whether the disable was deliberate
and, if not, to `systemctl --user enable --now` it.

## Finding
No action needed — the alert was stale. Verified live on tony-dell
(`ssh tony-dell`, BatchMode):

- `systemctl --user is-enabled lab-news-headlines-archive.timer` → `enabled`
- `systemctl --user is-active lab-news-headlines-archive.timer` → `active`
- `ActiveEnterTimestamp=Sun 2026-12-13 17:12:22 +07`
- Unit files installed at `~/.config/systemd/user/lab-news-headlines-archive.{service,timer}`
  at 17:08–17:10 today (2026-12-13), i.e. the job install from card
  `news-retention-prune` (OPS-2297) landed minutes before the sentinel alert.
- `list-timers`: NEXT = Fri 2027-01-01 09:24:36 +07 (monthly, `*-*-01 09:20`,
  persistent) — correct per `ssot.jobs.yml` `lab-news-headlines-archive`.

The sentinel snapshot that produced the card (17:16 capture / 17:27
"[still suspicious]") raced the install; by the time this dispatch ran the
unit was already enabled and active.

## Result
- Commits: none (no-op).
- Card comms posted: `no-op:` verification note via board-api comment.

## How to verify
```
ssh tony-dell 'systemctl --user is-enabled is-active lab-news-headlines-archive.timer; systemctl --user list-timers lab-news-headlines-archive.timer'
```

## lessons:
- Timer-sentinel alerts can race a same-day unit install — check `ActiveEnterTimestamp`/unit-file mtime on the host before treating "disabled" as real; the census snapshot may predate the install.
- New jobs added to ssot.jobs.yml today (lab-news-headlines-archive, wp-news-retention, card news-retention-prune) fire sentinel "disabled" alerts within the same hour the units are installed.
