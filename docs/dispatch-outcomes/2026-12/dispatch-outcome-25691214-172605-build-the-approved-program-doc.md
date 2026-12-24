# Dispatch outcome — trading-strategy-evaluation-program (shadow-alerts lane)

## What changed

Commit `6e687fed4e0` on `dispatch/25691214-172605-build-the-approved-program-doc`:

- `experiments/trading-strategy-eval/shadow_alerts.py` (new, ~940 lines) —
  daily shadow-alert lane for the Wave 1 Gods. Per run: upserts
  `data/set100_stocks` from the siamchart current-year EOD zip (same
  convention as `set-stock-screen`), recomputes wave_1 registry signals
  through the `score_wave1.py` engines (`load_stock_panel` /
  `run_monthly_score` / `load_mai` / `run_mai` — no re-implemented
  rules), diffs `~/set-eval/shadow-alerts/state.json`, and on material
  transitions appends `trading-opportunity-journal/v1` records to
  `journal.jsonl` (entry/exit records share `journal_id`, latest wins),
  POSTs a staged alert to board-api `/publish` kind=milestone (fans out
  to Telegram `set-stocks` topic via `project=set-stocks`, board comms,
  json ledger), and rebuilds wiki page
  `Reports:Trading-Strategy-Evaluation-Program/Journal` via `/wiki/page`
  behind a sha256 digest gate. First run bootstraps state + open journal
  entries with zero alerts.
- `docs/ssot/infrastructure/ssot.jobs.yml` — new `trading-shadow-alerts`
  job (tony_dell, `*-*-* 07:45:00`, persistent, 10m timeout) running the
  script from the gold-lab venv against the exec checkout.
- `systemd/generated/tony_dell/trading-shadow-alerts.{service,timer}` —
  rendered via `render-jobs.py --host tony_dell --ids trading-shadow-alerts`.
- `experiments/trading-strategy-eval/README.md` — script + job documented.
- `docs/ssot/jobs/experiments/2026-12-14-trading-strategy-shadow-alerts.yml`
  — job trail doc.

## Result

- Bootstrap executed for real on tony-dell against
  `~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/data`:
  `set100_stocks` refresh +0 rows (year zip already warm),
  neglect-liquidity as_of 2026-12-11 with basket
  [MOSHI,QH,GFPT,AURA,MEGA,JTS,STGT,TOA,CHG,MRDIYT], mai-dual-momentum
  FLAT. Journal opened 10 basket episodes with correct entry_weight
  (0.10) and streak-start entry dates; zero alerts emitted (bootstrap).
- Wiki page `Reports:Trading-Strategy-Evaluation-Program/Journal`
  published and verified live (pageid 529) — open-setups table carries
  real marks (e.g. MOSHI entry 40.25 → last 34.30, −14.78% unrealized).
- Second consecutive run: zero events, zero journal appends, wiki push
  skipped on unchanged digest — idempotent.
- Transition logic verified with synthetic picks: basket diff emits
  exit/entry/rebalance events and closes episodes with
  `actual_net_return_pct`; MAI diff verified across bootstrap /
  idempotent-rerun / new-SELL (correct `mai-exit` event + closed record).
- `render-jobs.py --check`: OK 491 jobs, 8 hosts. `ssot-validate-all`:
  0 errors. Pre-commit SSOT gate passed.

## Not done / follow-up

- **Timer NOT installed** — dispatch does not deploy, and enabling it
  before merge would fire against an exec checkout lacking the script.
  Install after merge + `chaba-repo-sync`:
  `python3 scripts/render-jobs.py --host tony_dell --ids trading-shadow-alerts --install`,
  then first-fire rc=0 evidence for card close-out (job-card done-when).
- No real `/publish` alert has fired yet by design — first alert lands on
  the next material transition (month-end basket rebalance ~2026-12-31 or
  an MAI flip).

## How to verify

- `git show 6e687fed4e0 --stat`
- `~/set-eval/shadow-alerts/state.json` + `journal.jsonl` on tony-dell
- Wiki: https://wiki.surf-thailand.com/index.php?title=Reports:Trading-Strategy-Evaluation-Program/Journal
- Dry run:
  `experiments/gold-thb-usd-causality/.venv/bin/python experiments/trading-strategy-eval/shadow_alerts.py --data experiments/gold-thb-usd-causality/data --state-dir /tmp/x --dry-run`

lessons:
- board-api `/publish` and `/wiki/page` validate `from` via job_actor — daemon callers MUST send an explicit lowercase daemon name (e.g. `trading-shadow-alerts`); omitting it falls back to the tailnet login (contains `@`) and 400s with "from must be an actor or a host/daemon name".
- MediaWiki table wikitext closes with a single `|}` AFTER all rows — an early `|}` after the `!` header silently truncates the table body.
- Bootstrap-then-diff jobs need the `key in seen -> skip` check BEFORE marking seen, or every run re-emits the full history as events.
- `/wiki/page` writes need `from` but not login creds locally — the door holds wiki creds server-side; verify pushes by fetching the page back through the same MediaWiki token-login flow board-api uses (`meta=tokens&type=login`), not `action=login` directly (403).
