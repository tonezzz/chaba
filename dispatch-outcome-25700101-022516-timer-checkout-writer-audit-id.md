# Dispatch outcome — timer-alert-idc03-checkout-writer-audit-idc03

## Summary

`checkout-writer-audit-idc03.timer` on idc03 was **already enabled and active** when this
dispatch ran — the alert was stale. Verified live over SSH:

- `systemctl --user is-enabled` → `enabled`
- `systemctl --user is-active` → `active`
- `UnitFileState=enabled`, `ActiveEnterTimestamp=Thu 2026-12-31 16:23:18 +07`
- `NextElapseUSecRealtime=Fri 2027-01-01 06:50:26 +07` (daily 06:50 cadence per ssot.jobs.yml)
- `list-timers` shows the timer loaded with NEXT scheduled; service `Result=success`,
  `ExecMainStatus=0` (service has no journal entries yet — first scheduled fire is 06:50
  today, which is normal for a daily timer installed 12-31 ~16:23).

Timeline reconstruction: job-auto-health-idc03 recorded `units-missing` for this unit pair
earlier on 12-31, the units were restored ~16:23 (timer ActiveEnterTimestamp), and the
timer-sentinel alert was captured at 15:53 — i.e. the alert raced the heal by ~30 min.
This is the same stale-alert pattern already documented in KNOWN_PITFALLS
(timer-alert-stale-failed-rerun / timer-alert-tony-dell-* cards): sentinel auto-close
appears to miss alerts whose condition heals before the next sentinel pass.

No changes were made — `enable --now` was unnecessary (and per KNOWN_PITFALLS would have
been a no-op on an already-active timer anyway).

## Verify

```
ssh idc03 'systemctl --user list-timers checkout-writer-audit-idc03.timer'
# expect: enabled timer with NEXT elapse ~06:50 daily
```

## spec_coverage

- item: "Determine whether checkout-writer-audit-idc03.timer disabled state on idc03 is deliberate; if not, systemctl --user enable --now it"
  status: done
  note: "Verified enabled+active with next elapse scheduled — no enable needed; condition had already healed before dispatch ran (stale alert)."

## lessons

- timer-alert cards captured during the units-missing window can race the heal: check
  `ActiveEnterTimestamp` vs the alert `at:` before assuming the fix is still needed.
- A daily timer with `Result=success` but zero journal entries is normal pre-first-fire;
  don't treat missing ExecMain evidence as failure — check NEXT elapse instead.
