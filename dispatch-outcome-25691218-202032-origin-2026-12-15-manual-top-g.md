# Dispatch outcome — recurring-set-gainer-loser-anomaly-scan-823be4

Card: `recurring-set-gainer-loser-anomaly-scan-823be4` (OPS-2603)
Branch: `dispatch/25691218-202032-origin-2026-12-15-manual-top-g`
Host: tony-dell worktree

## What changed

Turned the 2026-12-15 manual top-gainer scan (`/tmp/top_gainers.py`
pattern) into a recurring hypothesis generator, per spec:

- **`experiments/gold-thb-usd-causality/live/set_anomaly_scan.py`** (new)
  — daily scan: latest Yahoo daily bars for the SET50+SET100 PIT union
  (same `set_sector_rotation` loaders + `set_pit_stocks` panel the
  sector jobs use), top/bottom 25 gainers+losers by 1d change, each
  tagged with fine-sector mom12 rank/tercile, stock mom6/mom12,
  regime6m gate state, and MAI+USDTHB dual-momentum state. Gainters get
  OPS-2601 phenotypes (continuation / dead_cat / sector_laggard).
  Anomaly engine (state `data/set_anomaly_scan/state.json`, gitignored):
  - R1 `sector-<sec>`: >=3 momentum-fit (mom6>0) gainers in one sector
    over a trailing 7d window spanning >=2 run dates;
  - R2 `deadcat-dom` / R3 `cont-dom`: phenotype >=60% of gainers for
    >=2 consecutive runs.
  Only triggers file cards — deterministic ids `set-anomaly-<slug>`
  queued for dispatch (action.type=dispatch, executor=devin,
  lane=free_lane — conformance-frontier precedent); open cards get an
  evidence comment, done cards skipped. Every run posts one heartbeat
  comment to standing tracker card `set-anomaly-scan-tracker`
  (auto-created — already live, verified). Outputs
  `docs/reports/set-anomaly-scan-<date>.{json,md}`; holiday/stale-feed
  days exit 0 with no report.
- **`scripts/set-anomaly-scan-commit.sh`** (new) — vi-paper-commit.sh
  twin: pathspec-commits `docs/reports/set-anomaly-scan-*` with
  CHABA_ROLE_COMMIT_OK exec escape + git-safe-push.
- **`docs/ssot/infrastructure/ssot.jobs.yml`** — job `set-anomaly-scan`,
  host tony_dell, daily 20:30 Asia/Bangkok (after SET close so Yahoo
  .BK EOD exists), persistent, timeout 20m, condition_path on the
  script, exec chain = scan then commit.
- **`systemd/generated/tony_dell/set-anomaly-scan.{service,timer}`** —
  rendered via `render-jobs.py --host tony_dell`.
- **`docs/ssot/jobs/trading/2026-12-18-set-anomaly-scan.yml`** — runbook.

## Decisions worth noting

- **Dual-momentum from local CSVs, not Yahoo**: `^MAI` 404s on Yahoo;
  MAI+USDTHB now read `data/mai.csv` + `data/usd_thb.csv` with the
  `set_paper_trade.py` rule verbatim — the reported gate IS the traded
  gate.
- **R1 tightened beyond spec letter**: requires the sector cluster to
  span >=2 distinct run dates — a single-day sector burst (e.g. today's
  ENERG had 4 momentum-fit gainers) stays in the report, matching the
  "pattern REPEATS" intent.
- **Anomaly cards queue for dispatch** — the spec's flywheel line
  ("recurring anomalies become cards -> dispatch runs the event study")
  plus the conformance-frontier auto-queue precedent; the repeat-only
  gate is the spam control. Cards carry `agent_profile`-free action
  (free_lane maps to ops-readonly automatically, same as the OPS-2601
  eval card that ran successfully on this lane).

## Verification

- Full dry run against the tony-dell exec checkout data
  (`--root ~/CascadeProjects/chaba/experiments/gold-thb-usd-causality
  --no-board`): asof 2026-12-18, 288-symbol panel, 59 Yahoo fetch
  failures (consistent .BK 404s — DTAC/BPP/LHBANK/BIGC etc., verified
  not rate-limiting; recorded in `day_stats.fetch_failures`), regime
  FLAT (SET mom6 -9.5%), dual-mom False (MAI -3.96% / USDTHB +1.76%),
  17-sector ranking, phenotype mix cont=8 dead=10 lagg=6 — correctly
  NO trigger on day 1.
- `eval_anomalies` unit-tested: all three rules fire on synthetic
  multi-run state; single-date/single-run negatives stay silent.
- Board path verified live: `ensure_tracker()` created
  `set-anomaly-scan-tracker`, heartbeat comment posted.
- `render-jobs.py --host tony_dell --check`: OK 521 jobs; both jobs
  YAMLs parse.

## Pending (needs install — dispatch does not install units)

Job card done-when lacks `auto_done_when` install checks — per dispatch
rails this is flagged here: the card should not be treated as fully
done until, post-merge + `chaba-repo-sync` on tony-dell:
`render-jobs.py --host tony_dell --install` (or jobs-units-converge)
lands `set-anomaly-scan.timer`, `systemctl --user list-timers` shows it,
and the first 20:30 ICT run exits rc=0 (or a documented reason).
`condition_path` makes the unit skip cleanly until the script syncs.

## Known limitations (documented in runbook)

- ~59/288 PIT symbols currently 404 on Yahoo .BK — excluded from the
  1d ranking; the panel is unaffected.
- Sector mom12 is a daily-EW 252d approximation of the strategy's
  monthly mom12 — tagging-grade, not the ledger.
- Sector map is current-snapshot (not PIT) — same caveat as the sector
  eval.

lessons:
- Yahoo .BK coverage has holes: ~59 SET PIT tickers (incl. DTAC, BPP, LHBANK, BIGC) return consistent 404 "may be delisted" — not rate-limiting; scans must record fetch_failures and tolerate partial coverage.
- Yahoo has no ^MAI index symbol (404); the live dual-momentum inputs are local data/mai.csv + data/usd_thb.csv — use those for gate state, not Yahoo.
- Job-side report commits on exec checkouts need the vi-paper-commit.sh pattern (pathspec + CHABA_ROLE_COMMIT_OK + git-safe-push); kanban-commit does not sweep docs/reports/<job>-*.
- Auto-queued hypothesis cards precedent: action{type:dispatch,repo:chaba,executor:devin,lane:free_lane}+queue:true (conformance-frontier); free_lane auto-maps to ops-readonly profile.
