# Dispatch outcome — advisor-benchmark-loop-multi-venue-sugge-accdcd

Date: 2026-12-22 · Host: con01 · Attempt: re-run after 2x tony-omen failures

## What happened

The two prior attempts (tony-omen, 20:08 + 20:49 ICT) died in ~4s wall
clock with `exit=1` — the devin-task service crashed at startup before
doing any work. That is a host/executor infra failure, not a card-code
problem; nothing in the worktree could have caused or fixed it. This run
(on con01, devin lane) treated the dispatch as a verification + gap pass.

## Verification result — spec already shipped and live

All six BUILD items from the Tony spec (2026-12-15) are on master and
running in production on tony-dell:

1. **theories.json** — `gold-jump-hazard-regime` + `set-buy-zone-ladder`
   registered live (spec_version 2026-12-15.1), plus `dr80-buy-zone-ladder`
   and 14 shadow variants evolved since (extgate/gdxgate/bearveto etc.).
2. **live/advisor_emit.py** (424 lines) — daily producer; gold regime
   rules on latest `jump_hazard_{,thb_}abs2.csv` row, ACCUMULATE/DISTRIBUTE
   with offset_pct rung levels, SET/DR80 BUY_ZONE per-ticker BUY with
   -3/-6/-9% bids, entry+10d-refresh state dedupe, stale-input guards.
   VI correctly informational-only v1.
3. **forecast_resolve.py** — `_level_fills` per-level filled/first_fill_date
   over each horizon window, `level_fill_method: close_only` disclosed,
   `level_pnl_bp_vs_end`; `SET:`/`DR80:` asset support via stock CSVs.
4. **live/advisor_backtest.py** — replays `regime_action()` over full
   hazard history through the same `daily_outcome` resolver; reports in
   docs/reports/ (advisor-backtest-2026-12-15.md, jh-*.md series).
5. **gold-forecast-eval chain** — ssot.jobs.yml exec runs
   `advisor_emit -> forecast_resolve -> forecast_report -> probes` at
   08:10 ICT daily (emit-first fix landed 2026-12-16).
6. **Pulse MD** — `### Advisors — forecast benchmark` section live in
   docs/reports/portfolio-pulse-*.md with per-theory open counts +
   per-horizon hit% + scoreboard link.

Ledger is demonstrably accumulating (pulse-embedded report.json
timestamps): 111 preds/55 res (12-19) -> 136/88 (12-20) -> 154/89 (12-21)
-> 176/186 (12-22). Daily emit+resolve+report loop is healthy.

## What changed this run

One real gap found and fixed: `scripts/portfolio_pulse.py`
`advisors_section()` built the per-theory list only from resolved `cells`
in report.json, so any advisor with open predictions but zero resolved
cells was invisible. `set-buy-zone-ladder` and `dr80-buy-zone-ladder`
emit daily but their first resolutions only started landing ~Dec 20-23 —
they were missing from the pulse entirely. Fix: seed `theories` from
`open` prediction theory_ids too; they now render as
"N open · no resolved yet". Verified against a synthetic report.json
matching the live shape; `?` (theory_id-less) predictions are counted in
open but not rendered as a theory. Takes effect on tony-dell after merge
+ hourly chaba-repo-sync (portfolio-pulse runs the script in-place from
the exec checkout, 07:15 ICT — no unit install needed).

## Prior-failure note

tony-omen's devin-task service exited 1 in ~4s twice. Worth an infra look
(host devin CLI/auth/worktree provisioning) but out of scope for this
card — the card itself needed no code rescue.

## How to verify

- `git show` this branch: `scripts/portfolio_pulse.py` advisors_section
  seeds theories from open predictions.
- After merge + sync, tomorrow's `docs/reports/portfolio-pulse-<date>.md`
  Advisors section should list `set-buy-zone-ladder` / `dr80-buy-zone-ladder`
  with open counts even before their first resolutions.
- Live ledger health: prediction counts in successive pulse reports keep
  growing (~+20/day across all theories).

spec_coverage:
  - item: "theories.json += gold-jump-hazard-regime + set-buy-zone-ladder (pre-registered)"
    status: done
    note: "both live in experiments/gold-thb-usd-causality/theories.json spec 2026-12-15.1+; 15 evolved variants also registered"
  - item: "live/advisor_emit.py daily producer (gold regime rules, rung levels, SET buy-zone, dedupe, VI informational)"
    status: done
    note: "experiments/gold-thb-usd-causality/live/advisor_emit.py; wired first in gold-forecast-eval 08:10 ICT chain; ledger growing daily"
  - item: "forecast_resolve.py += level-fill outcomes + SET:<T> asset support"
    status: done
    note: "_level_fills close-only + level_pnl_bp_vs_end + SET:/DR80: resolution paths present"
  - item: "live/advisor_backtest.py historical replay -> scoreboard report"
    status: done
    note: "advisor_backtest.py + docs/reports/advisor-backtest-2026-12-15.md and jh-*/set-screen-backtest reports"
  - item: "wire advisor_emit into gold-forecast-eval exec chain (08:10 ICT, before resolve)"
    status: done
    note: "ssot.jobs.yml gold-forecast-eval exec: advisor_emit -> resolve -> report -> probes"
  - item: "Pulse MD small advisors section (open/resolved per theory, link benchmark)"
    status: done
    note: "section live since 12-15; this run fixed visibility gap for open-but-unresolved theories"
  - item: "benchmark each advisor vs realized outcomes; backtest before more advice"
    status: done
    note: "standing loop operating: ledger+resolver+report+pulse+CMS market-theory-benchmark; backtests precede every variant promotion (shadow status until evidence)"

lessons:
  - "Dispatch failures with ~4s wall clock / exit=1 are executor-startup crashes on the claiming host — check the host's devin-task unit, not the card diff."
  - "Pulse/report consumers that iterate only resolved-score cells silently hide advisors with zero resolutions yet — union open-prediction theory_ids into the listing."
  - "A re-queued card whose comms show the full spec already shipped+live is a verification pass, not a rebuild — confirm each BUILD item against master + production evidence, fix only real gaps."
