# Dispatch outcome — log-shipper-unit-description-keyword-selfmatch

## What changed

`scripts/ada/log-shipper.py` — the classifier no longer lets systemd
lifecycle bookkeeping self-match on keywords embedded in unit names and
`Description=` text:

- `classify()` now scores keywords against a stripped **signal body**:
  - `RX_LIFECYCLE_TRAILER` reduces `VERB unit.<suffix> - <description>`
    (and the no-description `VERB unit.<suffix>.` form) to the verb
    phrase only — the unit token is dropped too, because e.g.
    `rika-wx-alert` contains "alert" in the name itself.
  - `RX_UNIT_PREFIX` strips the `<unit>.<suffix>: ` colon-prefix used by
    `unit: Consumed … CPU time` and `unit: Failed with result …` lines.
- Kept signal: `Started`/`Stopped` still classify `restart`;
  `Failed to start/stop`, `Failed with result`, `Main process exited`
  still classify `failed`/`oom`.
- `KINDS` oom gained `code=killed` — those lines previously shipped only
  via the self-match bug (the code comment already declared them the
  unit-level OOM/signal record).
- `DROP` += `AER: Correctable`, `PCIe Bus Error: severity=Correctable`,
  `open-conn-track: timeout opening` (top signatures from the
  attribution doc; "Uncorrectable" cannot substring-match
  "Correctable", so fatal AER still ships).
- `GREP_DROP` (remote-side, saves wire) += `Consumed [0-9.]+s CPU time`
  and `(Starting|Finished|Reached|Deactivated) \S+\.<suffix> - `.

New tests: `tests/ada/test_log_shipper_filters.py` (16 cases). Job doc:
`docs/ssot/jobs/infrastructure/2026-12-22-log-shipper-lifecycle-selfmatch.yml`.
Commit `b6784fba928` on `dispatch/20261222-162514-found-2026-12-22-during-host-l`.

## Deployed + verified

- `install-log-shipper.py` run for mn01, idc02, tony-dell, tony-omen and
  idc03 (`--via tony-omen`); final file md5
  `cec290a9872be6e02c7c2d506fed2652` verified identical at
  `~/.local/share/log-shipper/log-shipper.py` on all 5 hosts. Pre-change
  copies kept as `log-shipper.py.bak-20261222` (rollback = copy back;
  the file is re-read every run, no daemon-reload needed).
- **Journal delta (real data):** idc03 user journal, last 6h — 161k
  entries, 20.5k GREP-matched. Old classify ships 6232 → new 4891
  (**−1341 lines, ~22%**). Per-kind: error 4325→2996; failed 1364→1352
  where all 12 dropped `failed` lines were `Starting/Finished
  job-health-sweep.service - …consecutive-failures…` lifecycle lines —
  the bug itself; deny/restart/oom unchanged.
- tony-omen kernel journal 24h: AER correctable lines now dropped.
- Post-install run-once on every host: `0 failed`; scheduled timers
  armed and firing normally.
- **Not deployed:** con01 and idc01 (ssh unreachable from mn01) — they
  keep the old classifier until the next fleet `install-log-shipper.sh`
  run.
- **Spot-check export not possible:** mddb-ops `:11026 /v1/search`
  still hangs >25s (known wedge from the attribution doc); ingest lane
  accepts writes so shipping continues. Re-check export when mddb
  recovers — expect `Finished/Starting/Consumed` docs for
  rika-wx-alert / *-watchdog / timer-sentinel units to stop appearing
  while `Failed to start`/`Failed with result` docs continue.

spec_coverage:
  - item: "strip the ' - <description>' suffix and/or match keywords only against the message body before the unit trailer"
    status: done
    note: "RX_LIFECYCLE_TRAILER + RX_UNIT_PREFIX in classify(); unit token dropped as well since names self-match"
  - item: "or add DROP patterns for pure bookkeeping shapes while keeping 'Failed to start' / 'Failed with result'"
    status: done
    note: "both layers implemented: client classify strip + remote GREP_DROP for Consumed/Starting/Finished shapes; failure kinds verified still shipping"
  - item: "audit remaining top signatures (kernel AER correctable ~3.5k/day on omen, tailscaled open-conn-track ~2-3k/day fleet) as DROP candidates"
    status: done
    note: "AER: Correctable + PCIe Bus Error severity=Correctable + open-conn-track timeout opening added to DROP; iwlwifi 'Data Link Layer' had no keyword-matching signature in 7d sample — noted as follow-up"
  - item: "done-when: steady-state lifecycle lines no longer reach host-logs for keyword-named units, genuine failure lines still ship — verified by shipper journal delta + spot-check export"
    status: partial
    note: "journal delta verified on real idc03/omen data (−22% matched on idc03 user lane, all drops are lifecycle); fleet deployed on 5/7 hosts; spot-check export blocked by mddb-ops search wedge (documented); con01/idc01 pending next fleet install"

lessons:
  - "The unit NAME itself can carry the keyword (rika-wx-alert, timer-alert-*) — stripping only the ' - description' trailer is not enough; the '<unit>: ' prefix and the unit token in 'VERB unit - desc' must leave the match surface too."
  - "systemd bookkeeping has TWO message shapes: 'VERB unit.service - Description' AND 'unit.service: Consumed/Failed with result …' — fixes must cover both."
  - "GREP_DROP is a grep -vE regex interpolated into the remote shell command AND reused for ha-cli plain-text output — patterns must be valid in both JSON-line and plain-text contexts."
  - "'Main process exited, code=killed' never actually classified (no KINDS match) — it only shipped via unit-name self-match; when removing a self-match bug, audit lines that were accidentally shipping."
  - "mddb-ops /v1/search can wedge for days while /ingest still accepts writes — shipper '0 failed' does not mean search/export verification is possible."
