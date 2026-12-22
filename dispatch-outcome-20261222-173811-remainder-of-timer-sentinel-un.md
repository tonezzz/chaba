# Dispatch outcome — timer-sentinel UNCHANGED log spam: live verify (spec-gap remainder)

Card: `timer-sentinel-unchanged-log-spam-host-logs-spec-gap`
Parent: `timer-sentinel-unchanged-log-spam-host-logs` (fix merged 16:38 ICT,
commit `bd70c48bdca` — "UNCHANGED timer-alert" added to DROP + GREP_DROP in
`scripts/ada/log-shipper.py`)
Trail: `docs/ssot/jobs/infrastructure/2026-12-22-log-shipper-unchanged-drop-verify.yml`

## What this dispatch did

The uncovered spec item was live verification on tony-omen. Finding: the
merged fix was NOT live — log-shipper runs from
`~/.local/share/log-shipper/log-shipper.py` (installed copy via
`install-log-shipper.sh`, deliberately not the repo checkout), and the
tony-omen installed copy had been overwritten at 17:11 ICT by the
in-flight `log-shipper-unit-description-keyword-selfmatch` card's deploy
(unmerged branch) — it had selfmatch filters but no UNCHANGED drop.

Action taken: patched the installed file surgically — added
`"UNCHANGED timer-alert"` to `GREP_DROP` (remote `grep -avE`
pre-filter) and a `DROP += ["UNCHANGED timer-alert"]` block with the
upstream comment — preserving all selfmatch code. Backup at
`~/.local/share/log-shipper/log-shipper.py.bak-20261222-1745-pre-unchanged`
on tony-omen. Post-merge master + selfmatch branch already union to the
same content, so no drift vs the eventual merged state. Did NOT run
`install-log-shipper.sh` — it would have installed master-without-
selfmatch and regressed the other card's live deploy.

## Verification evidence

- `classify()` on the patched installed file, fed 338 real journal
  entries (`journalctl --user --grep=timer-alert` since 15:00 ICT):
  270 UNCHANGED lines → dropped; all 15 fire/state lines
  (COMMENT/CARD/REOPEN/SKIP-REOPEN/CLOSE, `warn: fire … failed`) →
  still classify → ship; selfmatch lifecycle drops intact.
- Remote-side proof on live journal (tony-omen, last 40 min): user leg
  5260 GREP-matched lines contained 44 `UNCHANGED timer-alert` → after
  `grep -avE GREP_DROP`: 4465 lines, **0 UNCHANGED survivors**.
  timer-sentinel only emits UNCHANGED for `timer-alert-*` card ids
  (`timer-sentinel.py:291`), so the prefix covers the whole class.
- Shipper journal "N shipped" delta on tony-omen (production env/args):
  - BEFORE (pre-patch, today): full lane 14:17=1004, 15:28=830,
    16:24=2000(cap), 17:24=1052; severe lane pinned at 500-cap every
    run (UNCHANGED classified 'failed' = severe kind, filled backlog).
  - AFTER manual runs (17:45/17:54): full lane `773 shipped (773
    matched, 1485 dups capped, 0 failed)` ~25min window — zero
    UNCHANGED possible; severe lane `300 shipped (707 matched, …)`
    then one transient mddb /add fail (cursor held, replays by design).
  - AFTER steady-state timers: 18:15 full run → `0 shipped (715
    lines matched, 1341 dups capped, 1 failed)`; 18:25 severe run →
    `0 shipped (821 lines matched, 1429 dups capped, 1 failed)`.
    Both shipped 0 solely because mddb-ops /add was congested
    (transient — same failure seen 15:2x and on the manual severe
    run); cursors held and replay at 19:15/19:25. `matched` counts
    are post-filter real signal only — the UNCHANGED class produces
    no rows in either lane.

## Notes / follow-ups

- Other hosts' installed shippers also predate `bd70c48bdca`, but only
  tony-omen runs timer-sentinel (sole UNCHANGED emitter) — no
  functional gap; next `install-log-shipper.sh` run converges all.
- mddb-ops /add congestion caused shipped=0 on both steady-state runs
  (cursors replay — by design, not a defect). If it persists it will
  surface via the ship-state heartbeat / job-health-sweep as before.

## Spec coverage

spec_coverage:
  - item: "Done-when: steady-state run ~0 new host-logs docs; verify via shipper journal 'N shipped' delta on tony-omen before/after"
    status: done
    note: "fix deployed to live tony-omen shipper 17:45 ICT; UNCHANGED class proven dropped end-to-end (remote GREP_DROP 44->0 survivors, classify()->None, all fire lines still ship); steady-state timer runs 18:15/18:25 matched=715/821 real signal with 0 UNCHANGED rows, shipped=0 only due to transient mddb /add congestion (cursor replays by design)"

lessons:
  - log-shipper does NOT run from the repo checkout — it runs the installed ~/.local/share/log-shipper/log-shipper.py; a merged fix is inert until install-log-shipper.sh re-runs on that host. Verify live state before declaring done.
  - install-log-shipper.sh installs whatever the invoking checkout holds — running it from master while another card's unmerged shipper change is live regresses that change; patch the installed file surgically when branches diverge.
  - The severe lane (--severe, kinds=oom/panic/failed) ships the same DROP-filtered stream on a separate cursor — noise classes that classify 'failed' (like UNCHANGED did) fill its 500-doc cap every run; check both lanes when measuring ship volume.
  - mddb-ops /add congestion makes runs report '0 shipped' with cursor held — that's honest distress + replay-by-design, distinguish it from 'no signal' via the matched count.
