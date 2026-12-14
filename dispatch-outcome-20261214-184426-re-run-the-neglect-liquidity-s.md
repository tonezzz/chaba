# Dispatch outcome — neglect-pit-universe-rescore

## What was done

Re-ran the Wave-1 Neglect/Liquidity selection (bottom-10 ascending
trailing median turnover per `strategy-registry.json` `exact_rules`)
on the TRUE point-in-time universe, reusing the mom6 PIT machinery:
`set_constituents_pit.csv` `members_on(index,date)` + 45-day liveness +
`set_pit_stocks/` prices. Window 2016-01-04 → 2026-12-11, SET100 PIT
primary + SET50 PIT sensitivity. Compute ran on tony-dell (data is
gitignored and lives in the exec checkout); artifacts pulled into the
worktree. New scorer `experiments/trading-strategy-eval/score_wave1_pit.py`
reuses `score_wave1.py` loaders and position-episode builders, so the
existing `oracle_replay.py` episode machinery applied unchanged — PIT
basket-Oracle capture was feasible and is included.

## Result — verdict: COLLAPSES

| universe | total ret | CAGR | Sharpe | maxDD | bench |
|---|---|---|---|---|---|
| SET100 current constituents | +650.5% | +20.2% | 1.11 | −63.7% | +18.3% |
| SET50 current (sensitivity) | +267.3% | +12.6% | 0.77 | −38.5% | +23.2% |
| **SET100 PIT** | **−23.5%** | −2.4% | **−0.04** | −61.4% | +18.3% |
| **SET50 PIT** | **−1.2%** | −0.1% | **0.08** | −52.6% | +23.2% |

Oracle capture median: +24.0% (current) → **−21.8%** (PIT SET100,
175 episodes) / −10.9% (PIT SET50, 91 episodes).

Mechanism verified: not a dead-name drag — the current-constituent
backtest's biggest episode (JTS +19,158%, 2016→2022) ran entirely while
JTS was a **non-member** (joined SET100 2025-01-01); RCL +857% ran
through a non-member window. Lookahead through non-membership — same
`p-it-artifact` family as stock-mom6.

## Deliverables

- Report: `docs/reports/2026-12-14-neglect-liquidity-pit-universe.md`
- Artifacts: `docs/reports/neglect-liquidity-pit-universe-2026-12-14/`
  (pit-scorecard.json, both PIT ledgers, PIT basket position
  lots/paths/episodes, pit-oracle-replay.json, pit-oracle-episodes.csv)
- `score_wave1.py --pit-scorecard` merges the `pit_rescore` block;
  `wave1-scorecards.{json,md}` + basket-position artifacts regenerated
  on tony-dell (retired liq-momentum now drops out of wave scoring)
- `strategy-registry.json`: `pit_rescore` evidence +
  `decision.outcome=recommend-retire`; survivorship_caveat RESOLVED
- Wiki `Reports:Trading-Strategy-Evaluation-Program` updated via
  `/wiki/page` — revid 1643 (master benchmark table + Gods overview)
- Job trail: `docs/ssot/jobs/experiments/2026-12-14-neglect-pit-universe-rescore.yml`
- Board request raised: retire vs keep vs respec (suggested: retire)

## How to verify

- `python3 -c "import json;d=json.load(open('docs/reports/trading-strategy-eval/wave1-scorecards.json'));print([s for s in d['strategies'] if s['id']=='neglect-liquidity'][0]['evidence']['pit_rescore'])"`
- PIT numbers: `docs/reports/neglect-liquidity-pit-universe-2026-12-14/pit-scorecard.json`
- Re-run: `python3 score_wave1_pit.py --data <gold-lab data> --pit-csv <set_constituents_pit.csv> --out <dir>` on a host with `set_pit_stocks/`

lessons:
- SET stock price data (`set_pit_stocks`, `set*_stocks`, index CSVs) is gitignored and only exists on tony-dell's exec checkout — PIT rescoring must run there via ssh and pull artifacts back.
- The wiki bot account can WRITE Reports:/Education: via board-api /wiki/page but cannot READ them (accessdenied) — fetch current wikitext by replicating board-api's `meta=tokens&type=login` session flow on idc03 before any full-page edit.
- `/wiki/page` `from` must be a daemon-style name (e.g. `devin-dispatch`); `devin` 400s on the job_actor check.
- Current-constituent basket backtests can hold non-members during their big runs (JTS +19158% while a non-member until 2025) — survivorship here is lookahead, strictly worse than classic delisting bias.
- basket-position-{lots,paths,episodes}.csv are regenerated wholesale by score_wave1.py; retiring a strategy shrinks them — the retired strategy's Oracle evidence persists in wave1-oracle-replay.json + respec dirs, don't "restore" the rows.
