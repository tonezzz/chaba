# dispatch-outcome — aihub-credit-usage-sweep-exit-3-chrome-e-9ad05d (OPS-2195)

## What was found

The consec=9 exit-3 streak (2026-12-06 → 12-12) was **not** an MV3
service-worker suspend. Chrome was fully closed on tony-dell for ~55h
(Dec 10 01:32 → Dec 12 08:52, per systemd scope
`app-com.google.Chrome-656508` end / `app-com.google.Chrome-1612140`
start in job-runs.jsonl) while the LXQt session and the page-dump
bridge stayed up. The extension's 1-minute `chrome.alarms` poll works
fine whenever Chrome runs; the first post-recovery sweep (Dec 12 14:41)
self-recovered to rc=1 warn in 80.2s. The card's page-dump freshness
gap (stopped ~08:53-09:00) matches the browser being closed, not a
wedged worker.

Two real gaps made the outage expensive:

1. Nothing detected or repaired the missing browser — every 6h sweep
   burned its full 420s timeout and exit-3'd.
2. `expected_alert_exit: true` was declared but never honored in code:
   warn/crit exits carried no `ALERT_EXIT_MARKERS`, so job-health-sweep
   counted findings (e.g. devin_usage balance warn) as broken
   activations.

## What changed (commit b365b4c6fde on dispatch branch)

- `scripts/ops/aihub-credit-usage-sweep.py`
  - On consumption timeout with **no chrome browser process**, relaunch
    Chrome on the graphical session (env harvested from the session
    leader; transient `systemd-run --user` unit preferred, `setsid`
    fallback) and wait a second `--relaunch-wait` window (default 120s,
    sized under the unit's 10m `TimeoutStartSec`) before exit 3.
    `--no-heal` disables.
  - warn/crit runs now file deduped (12h, `~/.local/state/aihub-sweep/
    alerts.json`) board-api `/inbox` entries and print the exact
    `ALERT_EXIT_MARKERS` substrings, so `alert_exit_ok()` counts them
    as successful alerting activations; recovered conditions print
    `recovered (silent):` and clear.
- `stacks/web/public/apps/ai-hub-extension/page-dump-bridge.mjs`
  - Extension watchdog: heartbeat on extension-only endpoints
    (`/config` every poll tick, `/commands/ack`, `/page-dump`;
    `/commands` deliberately excluded — the sweep polls it).
    Extension silent >10min AND chrome absent → relaunch (10min gap);
    chrome up but ext silent → hourly wedged log only. `/status` gains
    a `watchdog` block.

## Verification

- `py_compile` + `node --check` clean.
- Live probes on tony-dell: `chrome_running()`→True,
  `session_env()`→DISPLAY=:0/x11, `systemd-run --user` works over ssh,
  board-api `/health` 200 in 60ms.
- Bridge smoke test on scratch HOME (fast tick): heartbeat flips
  `extensionAlive`, dead+no-chrome triggers relaunch which skips
  cleanly without session env.
- Alert path simulated: file → dedup mute → recovery; marker strings
  match `ALERT_EXIT_MARKERS` exactly; failed inbox post prints no
  marker (still counts as failure).

## Deploy path (dispatch cannot deploy)

- Sweep: merge → tony-dell `~/CascadeProjects/chaba` exec checkout via
  `chaba-repo-sync.timer` (15-min cadence on dell).
- Bridge: `ansible-playbook playbooks/aihub-bridge.yml --limit tony-dell`
  + `systemctl --user restart ai-hub-page-dump.service`. Until then the
  deployed Dec-4 bridge lacks the watchdog; the sweep self-heal works
  standalone.
- Extension: no change needed (background.js untouched).

## DONE WHEN status

7 consecutive green sweeps — first eligible run is the next calendar
tick (02/6:41 +07) after merge + repo-sync. Warn/crit exits count green
via alert markers; only genuine exit-3s still flag.

Trail doc: `docs/ssot/jobs/infrastructure/2026-12-12-aihub-sweep-chrome-closed-selfheal.yml`

lessons:
- tony-dell "session-restored" chrome puts its whole cmdline in argv[0] — /proc cmdline scans must normalize NUL-separated argv AND the flat-string shape, and match the browser process by "no --type= arg" not by exact argv.
- The sweep polls bridge GET /commands every 10s during its wait window — never use /commands as an extension-liveness heartbeat; the extension-only endpoints are /config (every poll tick via loadConfig), /commands/ack, /page-dump.
- expected_alert_exit is a code contract, not just a manifest flag: nonzero exits only stay green if stdout contains one of job-health-sweep's ALERT_EXIT_MARKERS substrings — verify marker text matches before relying on it.
- systemd-run --user works fine over non-interactive ssh on tony-dell, but pass XDG_RUNTIME_DIR/DBUS_SESSION_BUS_ADDRESS in the child env or it can't reach the user bus.
