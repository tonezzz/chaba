# dispatch outcome — kasset-trade-harvest-daily-cadence

## What changed

- `docs/ssot/infrastructure/ssot.jobs.yml` — `kasset-trade-harvest` (tony_dell):
  `on_calendar: 'Sun *-*-* 05:30:00'` → `'*-*-* 05:30:00'` (daily 05:30 ICT);
  first exec step `--search` → `--delta`; note rewritten for the new cadence.
  Also touched the `kasset-ext-watchdog` note text (Sun→daily wording only).
- `experiments/kasset-fund-recon/harvest/kasset-harvest.py` — new `--delta`
  mode (the card's cheaper-alternative path; daily full `--search` would
  refetch ~300 cached candidate bodies every run):
  - `fetch_delta()` queries `me/messages?$filter=receivedDateTime ge <since>`
    (paged, ≤1000) instead of the 5 `$search` calls; sender filtering and
    body fetch then only cover new mail.
  - Watermark `~/bank-harvest/kasset-delta-state.json` (`last_run`), 30 min
    overlap, 14-day fallback on first run.
  - `refresh_searches_if_stale()` re-runs the 5 `SEARCH_QUERIES` `$search`
    cache refresh automatically when `~/bank-harvest/kasset-search/` is >7d
    old — the weekly cache refresh is preserved inside the daily job.
    Manual `--search` remains the full reprocess path.
  - 0-candidate abort guard now skipped in delta mode (0 new mail is normal).
- Regenerated: `systemd/generated/tony_dell/kasset-trade-harvest.{service,timer}`,
  `docs/ssot/generated/jobs.tony_dell.yml` (+ catalog re-render; other host
  catalogs unchanged).

## Install + verification (tony-dell, this host)

- `render-jobs.py --host tony_dell --ids kasset-trade-harvest --install` →
  units at `~/.config/systemd/user/`, timer restarted.
- `systemctl --user list-timers kasset-trade-harvest.timer` →
  **NEXT Wed 2026-12-23 05:32:10 +07 (<24h)**, `OnCalendar=*-*-* 05:30:00`.
- `jobs-render-drift.py --repo-only` → 1 ok / 0 fail; `test_render_jobs.py`
  44 passed; SSOT validation passed on commit.
- Manual `systemctl --user start kasset-trade-harvest.service` → **rc=0,
  Result=success** (journal 13:45:06, 32s wall). Caveat: the unit's ExecStart
  runs from `~/CascadeProjects/chaba` (exec checkout), which still has the
  pre-delta script until this branch merges + `chaba-repo-sync` picks it up
  (15-min cadence on dell). To get honest rc=0 evidence now I seeded
  `kasset-delta-state.json` (last_run 2026-12-19T22:00Z ≈ last --search run)
  and ran the service once through a **temporary systemd drop-in** pointing
  ExecStart at this worktree's script; drop-in removed + daemon-reload after,
  `systemctl cat` confirms 0 worktree refs. The run itself was real:
  `delta since 2026-12-19T21:30Z: 500 msgs → candidates: 2 → wrote 173
  records (1 new)`; gmail harvest + recon also ran clean; watermark advanced
  to 2026-12-22T06:45:06Z.
- Note: restarting the timer at 13:44 triggered one immediate run against
  the stale exec-checkout script (`--delta` ignored → old no-flag path →
  abort rc=2, journal 13:44:32). Expected and self-healing: next scheduled
  fire is Wed 05:33, long after merge+repo-sync lands the new script. Any
  manual `systemctl start` before then will fail the same way — do not
  "fix" it by hand-editing the exec checkout.

## spec_coverage

- item: "Change kasset-trade-harvest cadence in ssot.jobs.yml (tony_dell): OnCalendar Sun *-*-* 05:30 -> daily"
  status: done
  note: on_calendar now `*-*-* 05:30:00`; rendered timer confirms.
- item: "Re-render units via render-jobs.py --host tony_dell --ids kasset-trade-harvest and install on tony-dell"
  status: done
  note: --install run; units live in ~/.config/systemd/user, timer restarted.
- item: "done-when: service_active evidence for kasset-trade-harvest.timer@tony_dell"
  status: done
  note: timer active, next elapse Wed 05:32 +07 (<24h).
- item: "done-when: first daily run rc=0 in journalctl"
  status: partial
  note: rc=0 run verified via temp drop-in (journal 13:45:06 Result=success);
    first SCHEDULED daily run is Wed 05:33 and needs merged code in the exec
    checkout — kanban-act's service_active/first-run gate covers the remainder.
- item: "manual systemctl start exits 0"
  status: done
  note: systemctl start rc=0 (via worktree drop-in; see caveat above).
- item: "cheaper alternative: delta mode in kasset-harvest.py; weekly --search stays for cache refresh"
  status: done
  note: --delta implemented + live-verified; caches auto-refresh >7d; --search
    retained for manual full runs.

## lessons

- Job cards that change BOTH ssot.jobs.yml exec args and the script they call
  have a code-lag window: units install instantly but ExecStart runs from the
  exec checkout, which only gets the new script after merge + repo-sync. A
  `systemctl --user start` in that window runs stale code — verify via a
  temporary drop-in override (removed after) or wait for the first scheduled
  fire.
- `systemctl --user restart <timer>.timer` can trigger an immediate service
  run (observed LAST=restart-time) — expect a surprise run when bouncing
  timers on oneshot jobs.
- Graph `$filter=receivedDateTime ge <ISO>` + `$orderby` works for delta mail
  pulls on this tenant; `me/messages` covers all folders, so no per-folder
  loop needed.
