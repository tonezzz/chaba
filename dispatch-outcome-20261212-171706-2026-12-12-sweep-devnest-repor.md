# dispatch-outcome — devnest-report-feed timeout fix

Card: `devnest-report-feed-exceeds-timeoutstart-4d1088`
Branch: `dispatch/20261212-171706-2026-12-12-sweep-devnest-repor` (commit `adac59d2abd`)

## Root cause

`devnest_report_feed.py` ran one `rclone lsf {remote}/sources/{key}.seen`
probe **per candidate report** found in the 168h window. Each gdrive
round-trip is slow; with enough reports in the window the unit burned the
full `TimeoutStartSec=180` and was SIGTERMed every run (consecutive
failures since 2026-12-06, per job-auto-health card).

## Fix (options a + c combined)

- `scripts/devnest/devnest_report_feed.py`: new `seen_keys()` does a
  single `rclone lsf {remote}/sources` directory listing per run and
  membership-checks locally — O(1) network calls regardless of window
  size. Removed the now-dead per-key `seen()` helper.
- `docs/ssot/infrastructure/ssot.jobs.yml`: `devnest-report-feed`
  `timeout: 3m` → `10m` (headroom for the rclone uploads and a large
  sources/ listing); note updated.
- `systemd/generated/tony_dell/devnest-report-feed.service`: re-rendered
  via `scripts/render-jobs.py --host tony_dell` → `TimeoutStartSec=600`.
  Unrelated `gold-tg-report` render drift was reverted to keep the diff
  scoped.
- `tests/devnest/test_report_feed.py`: new — pins single-listing
  behavior, marker parsing, listing-failure fallback, and seen-skip.

## Verify

- `python3 -m unittest tests.devnest.test_report_feed tests.devnest.test_gdrive_roots` — 8 tests OK.
- `python3 scripts/render-jobs.py --check` — OK 461 jobs, 8 hosts.
- After merge + tony-dell checkout sync + `daemon-reload`, the unit picks
  up `TimeoutStartSec=600`; done-condition is the service completing
  within timeout for 24h (check `journalctl --user -u
  devnest-report-feed.service` on tony-dell).

## Notes / follow-ups

- The `--max-age-hours 168 --max-new 10` window was kept — the feed's job
  is catching up on a backlog of durable reports; shrinking it would just
  defer submissions. With batched probes the window size no longer drives
  wall time.
- Pre-existing generated-tree drift (`gold-tg-report` units lag the
  manifest) was left alone — worth its own drift-remediation pass if not
  already covered by jobs-render-drift.

lessons:
- rclone `lsf` on gdrive is slow enough that per-item remote probes inside a 3m oneshot are a timeout bomb — batch directory listings once per run.
- `scripts/render-jobs.py --host <h>` re-renders ALL units for that host and surfaces unrelated manifest-vs-generated drift; revert unrelated files to keep dispatch diffs scoped.
- Timeout bumps belong in ssot.jobs.yml + re-rendered systemd/generated/, never hand-edited unit files.
