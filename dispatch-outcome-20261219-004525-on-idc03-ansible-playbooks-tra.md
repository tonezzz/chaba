# Dispatch outcome — trl-sweep-job (2026-12-19)

## What was built

The TRL weekly sweep actuator (card `trl-sweep-job`, OPS-2599), committed
as `0534dcbcceb` on `dispatch/20261219-004525-on-idc03-ansible-playbooks-tra`
(14 files, not pushed):

- `scripts/trading/trl_sweep.py` — sweep engine. Reads board via board-api
  `GET /cards` (loopback `127.0.0.1:8787`, tailnet fallback), reads
  `docs/reports/trading-lifecycle/<card>/stage-<n>.json` artifacts from the
  repo checkout, evaluates frontier gates via `trl_stage.py`, and:
  - maps every `trading-|edge-exhaust-|signal-geom-|vi-|trl-` card to a TRL
    stage (`infra` / `legacy` / `awaiting-entry` / `advance-owed` /
    `in-progress` / `rework` / `stalled` / `terminal` / `human-gate`);
  - detects stalls (>7d owed work) and inter-artifact gaps on retrofit
    cards (retrofit covers the pre-earliest prefix; dead-verdict shortcut
    to stage-6 excused; dead/terminal frontier owes nothing);
  - auto-files ONE next-stage dispatch card per strategy per run — the
    lowest owed stage only — via `trl_stage.next_stage_payload`
    (deterministic `trl-<strategy>-s<n>-<hash6>` ids; existing board ids
    skipped, done-column hits flagged `exists-done-anomaly`, stage-8 LIVE
    never auto-filed);
  - writes `docs/reports/trading-lifecycle/sweep-<date>.{md,json}` +
    stable `stage-map.json` (the trl-scoreboard-page feed);
  - posts ONE digest `/comment` to `trading-lifecycle-program`;
  - TRIPWIRE: runtime >30min OR stall_ratio >50% of mapped cards →
    stages 1-5 render collapsed as `eval` + decision card
    `trl-stage-collapse-eval` filed (map stays collapsed until resolved).
- `scripts/trading/trl-sweep-commit.sh` — pathspec commit+push of the
  report artifacts (vi-eval-commit.sh twin, `CHABA_ROLE_COMMIT_OK` exec
  escape + `git-safe-push.sh`).
- `ansible/playbooks/trading-lifecycle-sweep.yml` +
  `ansible/roles/trading-lifecycle-sweep/` — actuator. Default/check mode
  runs the read-only dry-run (`--no-report`, `check_mode: false` so `--check`
  shows the real stage map); apply gated on `-e trl_sweep_apply=true
  -e card_id=...` then runs `--apply` + commit script.
- `docs/ssot/infrastructure/ssot.jobs.yml` — job `trading-lifecycle-sweep`,
  host `idc03`, `Sun *-*-* 08:00:00 Asia/Bangkok`, persistent, 30m timeout,
  exec chain `trl_sweep.py --apply` → `trl-sweep-commit.sh`.
- `systemd/generated/idc03/trading-lifecycle-sweep.{service,timer}` —
  rendered units committed (render-jobs --check clean, jobs-render-drift
  --repo-only clean after regenerating `docs/ssot/generated/jobs.idc03.yml`).
- `tests/test_trl_sweep.py` — 25 unittests (scope/infra classification,
  gap detection, stage-map statuses, stall horizon, tripwire, action
  dedup/live-gate). 54 tests pass total with test_trl_stage.
- `docs/ssot/jobs/trading/2026-12-19-trl-sweep-job.yml` — runbook.
- `docs/reports/trading-lifecycle/sweep-2026-12-19.{md,json}` +
  `stage-map.json` — first dry-run report (the verification artifact).

## Verification (dry-run, live board)

`python3 scripts/trading/trl_sweep.py` on idc03:

```
TRL-SWEEP DRY-RUN date=2026-12-19 scanned=74 mapped=5 stalled=0 ratio=0%
collapsed=False tripwire=clean elapsed=0.2s
  next-stage edge-exhaust-sector-mom12-pit s3+1 -> trl-sector-mom12-s4-d19648: would-file
```

Stage map is correct for the current board: 74 in-scope cards scanned;
5 TRL-mapped — `edge-exhaust-sector-mom12-pit` PAPER/marginal
in-progress with owed stage-4/5 gaps (the schema report's documented
known-gap; first `--apply` files `trl-sector-mom12-s4-d19648`, the exact
id the schema report predicted), `edge-exhaust-candlestick-screen` and
`edge-exhaust-mom6-pit-verify` terminal dead at VERDICT, 2 awaiting-entry
IDEA cards; 16 legacy (done pre-TRL) + 53 infra (program/tooling). Low
mapped count is correct — TRL is 4 days old.

## Not done / how to finish

- **Units are committed but NOT installed** — dispatch close-out does not
  install units. After merge + repo-sync on idc03: `jobs-units-converge`
  (or `render-jobs.py --host idc03 --ids trading-lifecycle-sweep
  --install`) activates the timer; first live fire is next Sun 08:00
  ICT (or run the playbook apply manually).
- First real `--apply` will file `trl-sector-mom12-s4-d19648` (BOOK stage)
  and post the digest to `trading-lifecycle-program`. Deliberately not
  fired from this dispatch — board mutations stay with the deployed job.
- Card has no `pipeline: ci` field and no `auto_done_when` install checks —
  per dispatch rails the card will hold in review until the timer is
  actually active; that is expected, not a failure.

## Lessons

- Card titles are prose — infra/keyword classification must match id slugs
  only; matching title text false-positived 'audit'/'tooling' onto real
  strategy cards and collapsed the mapped set to 3.
- `render-jobs.py --host <h>` rewrites ALL of a host's generated units —
  run it and check `git status` for unexpected drift before committing;
  `docs/ssot/generated/jobs.<host>.yml` (render-jobs-catalog.py) is a
  second artifact jobs-render-drift gates on — regenerate both.
- ansible `command`/`shell` tasks are skipped under `--check` unless the
  task sets `check_mode: false` — for a read-only probe task that IS the
  check output, set it explicitly or `--check` verifies nothing.
- `trl_stage.next_stage_payload` ids are deterministic
  (`trl-<strategy>-s<n>-<hash6>`) — dedupe against the fetched board
  BEFORE POSTing, because `on_exists=queue` would re-arm a done card.
