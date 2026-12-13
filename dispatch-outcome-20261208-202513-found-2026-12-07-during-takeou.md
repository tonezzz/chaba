# dispatch outcome — opencode-models-verify timer bad OnCalendar

Card: `opencode-models-verify-timer-bad-oncalendar-a1f3c9`

## What was found

The reported bug (`OnCalendar=*:*:28:00` unparseable, timer inert) was
**already fixed in SSOT** before this dispatch ran. Commit `973ac02a459`
(2026-12-05, "timer-catalog batch-2 follow-up") rewrote all five
`opencode-models-verify` `on_calendar` values in
`docs/ssot/infrastructure/ssot.jobs.yml` from `*:*:MM:00` to
`*-*-* *:MM:00`. Verified: all 171 distinct `on_calendar` values parse
cleanly under `systemd-analyze calendar`, and `scripts/render-jobs.py
--check` passes (435 jobs, 8 hosts). The generated units under
`systemd/generated/<host>/` are correct.

The live failure on idc03 was **stale systemd user-manager state**: the
corrected unit file was on disk, but the manager still held the old bad
calendar in memory (`Trigger: n/a`, journal "bad unit file setting",
`list-timers` NEXT=`-`).

## What was done (live remediation, all reversible)

- `opencode-models-verify.timer`:
  - **idc03** — was wedged; `stop` + `daemon-reload` + `start` → NEXT
    21:29, fired 20:29:15, service `Result=success`.
  - **tony-dell** — same wedged state; same fix → NEXT 21:27.
  - idc02, con01, tony-omen — already healthy, untouched.
- Fleet sweep for the same signature (active timer + OnCalendar +
  `NextElapseUSecRealtime` empty) found 4 more wedged timers, all fixed
  the same way:
  - idc03: `jev-lane-probe.timer`, `job-health-sweep.timer`
  - idc02: `log-shipper.timer`
  - tony-omen: `devin-dispatch-watch.timer` (needed a second `restart`
    after reload on systemd 259)
- No repo code changes were needed; SSOT and generated units were
  already correct.

## Deliverables

- `docs/ssot/jobs/ops/2026-12-08-opencode-models-verify-timer-oncalendar.yml`
  — full trail: root cause, per-host remediation, verification commands,
  lessons. Committed on the dispatch branch (`fd169c23537`).
- Card comms posted with the summary.

## How to verify

```
# per host
systemctl --user list-timers opencode-models-verify.timer --no-pager
systemctl --user show <unit>.timer -p NextElapseUSecRealtime
systemd-analyze --user verify opencode-models-verify.timer
```

Fleet-wide stuck-timer scan (run on each host):

```
systemctl --user list-units --type=timer --state=active --plain | \
  awk '{print $1}' | while read t; do
    n=$(systemctl --user show $t -p NextElapseUSecRealtime --value)
    c=$(systemctl --user cat $t | grep -c '^OnCalendar')
    [ -z "$n" ] && [ "$c" -gt 0 ] && echo "STUCK: $t"
  done
```

## Notes

- `daemon-reload && restart` in one shot did NOT reliably clear the
  stale elapse; `stop` → `daemon-reload` → `start` did (occasionally a
  follow-up `restart`). Worth remembering after any fleet re-render.
- No `needs-input`, no open requests. Board comms posted.

lessons:
- A corrected OnCalendar on disk does not un-wedge a live timer — systemd caches the old spec; NEXT=`-` / empty NextElapseUSecRealtime on an active timer is the tell.
- Reliable un-wedge sequence: `systemctl --user stop <t>; daemon-reload; start <t>` — plain `restart` can leave next_elapse stale (seen on systemd 249 and 259).
- After any batch re-render/install of job units, sweep ALL active calendar timers for the empty-NextElapse signature, not just the reported one — 4 collateral timers were wedged the same way.
