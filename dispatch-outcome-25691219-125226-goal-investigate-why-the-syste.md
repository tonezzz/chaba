# Dispatch outcome — timer-alert-idc03-quadlet-catalog-audit

## What was found

`quadlet-catalog-audit.service` on idc03 has failed with `result=exit-code`
(rc=1) **every day since 2026-12-11 08:34** — the exact run the card cites.
The 12-11 journal rotated out, but `~/var/chaba/reports/job-runs.jsonl`
records rc=1 on 12-11,12,13,14,15,16,18,19, and the surviving 12-18/12-19
journals show the identical traceback:

```
File ".../scripts/ops/quadlet-catalog-audit.py", line 193, in main
    total_u += len(v["UNKNOWN"]); total_d += len(v["DRIFT"])
KeyError: 'UNKNOWN'
```

## Root cause

Commit `f8a9b3fd500` (2026-12-10 10:11 +07, OPS-2145 basename-collision
work) added a `__repo_collisions__` pseudo-host to the `report` dict
carrying only a `COLLISION` key. The dedup/inbox logic was updated to
exclude it, but the human summary print loop only skips
`__repo_mirror__`, so `v["UNKNOWN"]` raises `KeyError` after all six real
hosts audit successfully — the audit completes, the process exits 1 at
the reporting stage. First post-commit timer run: 12-11 08:33 → matches
the card timestamp exactly.

## What changed (committed on dispatch branch)

- `scripts/ops/quadlet-catalog-audit.py` — skip `__repo_collisions__`
  alongside `__repo_mirror__` in the summary loop (one-line fix).
- `docs/reports/triage/2026-12-19-idc03-quadlet-catalog-audit.md` —
  full root-cause writeup with journal evidence and timeline.

Commit: `38a072fa0e7` on `dispatch/25691219-125226-goal-investigate-why-the-syste`.

## How to verify

- `python3 -m py_compile scripts/ops/quadlet-catalog-audit.py` — clean.
- After merge, the unit runs the script from idc03's served checkout
  (`~/CascadeProjects/chaba-tony-dell`), which tracks master — no
  reinstall needed. Next daily run (~08:31 +07) should print the
  `TOTAL unknown=… drift=… mirror-diverged=… collisions=…` line and
  exit 0; check `journalctl --user -u quadlet-catalog-audit.service`
  and `job-runs.jsonl` on idc03.

lessons:
- Timer-alert cards citing a single past run often mask a *recurring* failure — check `~/var/chaba/reports/job-runs.jsonl` on the host for the full rc history; journal rotation may have eaten the cited run.
- Adding a pseudo-host key to a results dict: audit every consumer loop, not just the dedup/state path — the print loop and the inbox-sig builder are separate filters.
