# Dispatch outcome — nest-mgr.py burns ~18% CPU continuously on idc03

Card: `nest-mgr-py-burns-18-cpu-continuously-on-7f79d3` (OPS-2094)
Date: 2026-12-08 · runner: con01 dispatch worktree → deployed on idc03

## What was found

Profiled one tick on idc03 (cProfile on `nest-mgr.py --once --dry-run`;
py-spy could not attach to the live PID — yama `ptrace_scope=1`, no
passwordless sudo — so the child-process profile was used instead; live
file md5-matched the repo copy exactly).

- `card_claims()` = **41.1s of 44.9s cumulative (~92%)**: it ran
  `yaml.safe_load` on all **620** kanban card files every 60s tick — and
  **zero** card files on idc03 even contain the string `nest_node`, so
  the whole scan produced `{}`.
- `discover_units()` spawned ~22 `systemctl --user show` subprocesses per
  tick.
- Health probes / MDDB registry GET / state write: ~0.3s — negligible.

Baseline: one tick = 12.85s wall / **10.70s user CPU** → ~18% of a core
at TICK_S=60, matching the reported burn exactly.

## What changed

`stacks/services/nest-mgr/nest-mgr.py` (repo + deployed copy on idc03 at
`~/.local/share/nest/nest-mgr.py`, backup `nest-mgr.py.bak-20261208-ops2094`,
service restarted):

1. `card_claims` — per-file claims cache keyed on `(mtime_ns, size)` plus
   a `"nest_node"` substring pre-filter: unchanged files cost one `stat()`,
   claim-free files never reach the YAML parser, cache pruned to the live
   glob set. Claim semantics (sorted order, later card wins, `card:<id>`)
   unchanged — verified with a synthetic cards dir.
2. `discover_units` — all candidate `systemctl --user show` calls batched
   into ONE dbus call (`-p Id` added; blank-line-separated blocks). Any
   name the batch didn't answer gets an individual show, so partial
   failure degrades to the old per-unit behavior. Verified against con01's
   real user manager: 16/16 units resolved incl. a bogus name.

TICK_S=60 / PUBLISH_S=900 unchanged — the tick is now cheap enough that
cadence needed no change.

## Verified

- Dry-run tick after fix: **3.09s wall / 0.46s user CPU** (~23x less).
- Live service, 130s window (2 ticks): CPUUsageNSec delta 0.32s =
  **0.69% of one core** (was ~17.9%) — ~4.2 CPU-h/day freed on idc03.
- `manager-state.json` fresh (<1min), 23 nodes, mode `monitor`, no tick
  errors in journal; next scheduled publish unchanged.
- `pytest tests/nest_mgr` — 31 passed.

## How to verify

```
ssh idc03 'systemctl --user show nest-mgr.service -p CPUUsageNSec'
# sample twice ~2min apart; delta/wall should be ~0.7% of a core
journalctl --user -u nest-mgr.service --since -10min   # no tick errors
```

## Trail

- Job doc: `docs/ssot/jobs/nest/2026-12-08-nest-mgr-tick-cpu.yml`
- Repo diff: `stacks/services/nest-mgr/nest-mgr.py` on this dispatch branch

## Notes / follow-ups

- Other fleet hosts run the same installed copy; rollout is
  `stacks/services/nest-mgr/install.sh <hosts>` — left for the operator
  (card scoped idc03).
- Installed copies drift from repo silently (same failure mode as the
  2026-10-13 :11023 port card) — a hash-check in host audit would catch it.

lessons:
- py-spy can't attach under yama ptrace_scope=1 without sudo — profile a
  child process instead (`py-spy record -- python3 …` or cProfile on a
  --once/--dry-run entrypoint).
- Board-scan loops that yaml-parse every card per tick scale with the
  board, not the workload — cache on (mtime,size) + substring pre-filter.
- `systemctl --user show` accepts multiple units in one call; output
  blocks are blank-line separated and each carries `Id=<unit>`.
