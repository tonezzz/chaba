# Dispatch outcome — monitor-bangkok-flood-situation-23f90b

**Card:** monitor-bangkok-flood-situation-23f90b ("Monitor Bangkok flood situation", ref OPS-2557)
**Host:** tony-dell (dispatch ran locally on tony-dell)
**Date:** 2027-01-02
**Result:** no-op — spec already fully implemented and verified live as the existing `flood-alert` job.

## What was found

The card's answered request (Tony, 2026-12-20) asked for "a scheduled script
that scrapes Bangkok flood data and logs to systemd/journal" on tony-dell.
That capability already exists and is healthy:

- **Script:** `scripts/ada/flood-alert.py` (chaba repo) — scrapes Google News
  RSS feeds for Bangkok flood coverage (`น้ำท่วม กรุงเทพ`, Bang Phli,
  Samut Prakan, plus Saraburi/Rayong/Pattaya leaf pages) via the shared
  `flood-news-update.py` machinery, classifies severity, pushes batched
  alerts to HA, and writes an `ada-cms-automation/flood-alert` state doc.
- **Job declaration:** `docs/ssot/infrastructure/ssot.jobs.yml` →
  `id: flood-alert`, `host: tony_dell`, `every: 15m`, `persistent: true`
  (added under card flood-situation-alert-system-9f3407; manifest entry
  restored 2026-10-22 after being lost once).
- **Rendered + installed units:** `systemd/generated/tony_dell/flood-alert.service`
  and `.timer` are committed; `~/.config/systemd/user/` copies are
  byte-identical (diff-verified).
- **Live state (verified 2027-01-02 ~11:20 ICT):**
  - `systemctl --user is-enabled flood-alert.timer` → `enabled`
  - `systemctl --user is-active flood-alert.timer` → `active` (waiting),
    next trigger ~11:22, cadence 15 min
  - `flood-alert.service` last ran 11:08, `Result=success`,
    `ExecMainStatus=0`; runs every 15 min all morning
  - Journal carries structured output each run: script summary lines
    (`3 items scanned, nothing new at/above warning (quiet x69)`) plus the
    job-emit JSON record
    (`{"ok": true, "job": "flood-alert", "service_result": "success", "rc": 0, ...}`)
  - `python3 scripts/ada/flood-alert.py --dry-run` run from this worktree:
    rc=0, fetched live RSS items (incl. a fresh Thai Bangkok flood item),
    classified severities — the scrape path works end-to-end right now.
- **History:** the auto-pinned chronic card `job-chronic-flood-alert-tony-dell`
  auto-closed 2026-12-18 when the job recovered; no active failure card.

The wider flood-monitoring loop also already exists on other hosts and was
not in this card's scope: `news-flood` (idc03, hourly RSS fetch),
`ada-flood-news`/`flood-news-update.py` (con01, 15m CMS page refresh).

## spec_coverage

```yaml
spec_coverage:
  - item: "scheduled script on host tony-dell using the chaba repo"
    status: done
    note: "scripts/ada/flood-alert.py + ssot.jobs.yml job flood-alert (host tony_dell, every 15m) — pre-existing"
  - item: "scrapes Bangkok flood data"
    status: done
    note: "Google News RSS queries for น้ำท่วม กรุงเทพ/Bang Phli/Samut Prakan etc.; --dry-run fetched live items rc=0"
  - item: "logs output to systemd/journal"
    status: done
    note: "journalctl --user -u flood-alert.service shows per-run summary lines + job-emit JSON every 15m"
  - item: "systemd service and timer active on tony-dell, executing successfully"
    status: done
    note: "flood-alert.timer enabled+active; flood-alert.service Result=success rc=0 at 11:08 ICT"
  - item: "done-condition verified"
    status: done
    note: "all of the above verified live on tony-dell 2027-01-02; units committed at systemd/generated/tony_dell/"
```

Note on job-card install evidence: this card carries no `auto_done_when`,
but the equivalent evidence already exists — committed rendered units at
`systemd/generated/tony_dell/flood-alert.{service,timer}`, timer
`enabled`+`active` on tony-dell, and repeated rc=0 service runs.

## Changes made

None to code/config — the requested capability predates this card. This
dispatch only adds this outcome doc.

## Observations / follow-ups

- Every run logs `warn: flood-hub-status doc unreachable (HTTP Error 404)`.
  The producer (`flood-hub-poll.py`) was built for idc01, which was retired
  2026-11-14, and the whole Google Flood Hub slice is gated on waitlist/API-key
  approval (card flood-hub-integration, done/blocked). Benign warn-only noise;
  filed a follow-up card to decide redeploy-vs-strip when the key lands.
- Card's `verify:` line mentions "BMA flood alerts or traffic advisories" —
  current coverage is Google News RSS (Thai+EN), not a BMA source directly.
  If Tony wants an actual BMA feed, that is a new spec, not this card.

lessons:
- Job cards whose spec is "a scheduled script that does X on host H" can be
  no-ops: check `ssot.jobs.yml` + `systemd/generated/<host>/` + live
  `systemctl --user` state first — chaba already runs dozens of declared jobs.
- `flood-alert.py --dry-run` is a safe live verification: fetches real RSS,
  classifies, no state writes, no pushes.
- `systemctl --user show <unit> -p Result,ExecMainStatus` is the quickest
  producer-proof for oneshot job health; pair with `journalctl --user -u`
  for the consumer-visible log lines.
