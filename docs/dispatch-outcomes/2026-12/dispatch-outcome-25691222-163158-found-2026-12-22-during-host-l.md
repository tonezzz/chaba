# Dispatch outcome — timer-sentinel UNCHANGED log spam → host-logs

Card: `timer-sentinel-unchanged-log-spam-host-logs`
Branch: `dispatch/25691222-163158-found-2026-12-22-during-host-l` (commit `bd70c48bdca`)

## What changed

`scripts/ada/log-shipper.py` — option (b), shipper-side drop:

- Added `"UNCHANGED timer-alert"` to `DROP` (client-side classifier) and to
  `GREP_DROP` (remote-side `grep -avE` pre-filter, kept a strict subset of
  DROP per the file's own rule).
- Rationale: `timer-sentinel.py` prints `UNCHANGED <card-id>: <body>` for
  every still-open `timer-alert-*` card each 10-min tick; the body carries
  failure keywords (`result=exit-code`, `failed`, …) so the server-side
  GREP matched ~7k docs/day on tony-omen (~12% of that host's ship volume,
  ~12,412 docs over 2026-12-18/19 UTC per the attribution job doc).
- All card ids the sentinel fires start with `timer-alert-`
  (`timer-alert-<host>-<timer>`, `timer-alert-collector`,
  `timer-alert-host-<host>`), so the prefix covers the whole class.
- Safety: `[still suspicious]` COMMENT lines print as `COMMENT timer-alert-…`
  and new fires print `CARD …` / `REOPEN …` — none contain the dropped
  substring, so they still ship. Verified by loading the module and running
  `classify()` on representative lines: UNCHANGED → `None`, COMMENT/CARD/
  REOPEN → `'failed'` (ships).

## Verification

- `python3 -m pytest tests/ada/test_log_distillation.py` — 6 passed.
- classify() spot-check above.
- Live "N shipped" delta on tony-omen: NOT verifiable in this dispatch —
  log-shipper runs from each host's exec checkout (`~/CascadeProjects/chaba`),
  which syncs from master via `chaba-repo-sync.timer` after merge. Once
  merged + synced, the next shipper tick should show the UNCHANGED class
  gone from shipped counts (~7k/day reduction on tony-omen expected).

## Spec coverage

spec_coverage:
  - item: "Fix direction (a) sentinel-side reformat OR (b) shipper-side DROP"
    status: done
    note: "chose (b): 'UNCHANGED timer-alert' added to DROP + GREP_DROP in scripts/ada/log-shipper.py (commit bd70c48bdca)"
  - item: "[still suspicious] COMMENT lines and real FIRE lines must keep shipping"
    status: done
    note: "verified via classify(): COMMENT/CARD/REOPEN lines still return 'failed' and ship; only the 'UNCHANGED timer-alert' prefix is dropped"
  - item: "Done-when: steady-state run ~0 new host-logs docs; verify via shipper journal 'N shipped' delta on tony-omen before/after"
    status: partial
    note: "code fix committed + unit-verified; live journal delta requires merge + exec-checkout sync on tony-omen (post-dispatch), then compare shipper 'N shipped' before/after — recommend the reviewer confirm ~7k/day drop on the next sweep"

lessons:
  - timer-sentinel's UNCHANGED heartbeat lines are pure noise to host-logs; any future sentinel print prefix that restates an open condition should get a matching shipper DROP entry at introduction time.
  - GREP_DROP (remote grep -vE) and DROP (client classifier) must be kept in sync — the file comments call GREP_DROP a strict subset of DROP.
