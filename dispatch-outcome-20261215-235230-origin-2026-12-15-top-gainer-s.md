# Dispatch outcome — set-daily-gainer-follow-through-eval-do-bc89a5

Card: OPS-2601 — SET daily-gainer follow-through eval (do hot-sector
pops continue or revert?).

## What was done

- Staged gitignored lab data into the worktree from the tony-dell exec
  checkout (`experiments/gold-thb-usd-causality/data/`: `set.csv`,
  `set_pit_sectors.csv`, `set_pit_stocks/` 295 files;
  `set_constituents_pit.csv` already tracked) and built a local `.venv`
  (pandas/numpy).
- New eval `experiments/gold-thb-usd-causality/research/
  set_daily_gainer_eval.py` — reuses `set_sector_rotation.py` loaders;
  events = daily ret ≥+3% / ≥+5% / top-decile; conditioners = fine-
  sector mom12 tercile (daily EW sector returns, 252d) × stock mom6
  (126d) sign × SET mom6 regime; outcomes = fwd 1/5/21d EW mean +
  median + hit vs same-conditioner baseline; cost sf.COST 0.15%
  (LS net = −0.30%); plus an event-driven daily LS sim (regime gate
  lagged 1d, turnover-charged) and a per-offset daily-path profile.
- Deliverables: `docs/reports/set-daily-gainer-2026-12-15.md` + `.json`.
- Registered `set-daily-gainer-ls` in
  `experiments/trading-strategy-eval/strategy-registry.json`
  (status `candidate`, wave 2, no paper_summary).

## Result

**Phenotype split confirmed, but the harvestable edge is the DAY-1
reversal spread, not 21-day continuation.**

- Continuation cell (top-tercile sector + mom6>0 gainers): fwd21
  +2.40% vs +1.90% same-cell baseline — mostly up-regime beta.
- Negative-mom6 gainers revert below baseline at ALL horizons in ALL
  regimes (fwd1 −0.4…−1.5%).
- cont−deadcat LS spread: +0.5…+3.7% per event gross in up regimes,
  ~0/negative when SET mom6 ≤ 0 — same regime gate as sector-mom12;
  strategy is FLAT in the current regime.
- Daily-path profile (no survivor gate) shows ~2/3 of the up-regime
  21d spread is realized on day 1 (dead-cat short leg −39…−62bp);
  ≥+5% pops then drift NEGATIVE days 2–21. Endpoint fwd21 stats
  overstate the edge ~3× (t+h live-gate survivorship + compounding +
  event overlap).
- Tradeable sim: only h=1 survives costs — regime-gated net Sharpe
  1.75 (≥3%) / 2.97 (≥5%) in-sample, but avg <1–3 names/leg (tiny,
  idiosyncratic-name-dominated baskets, maxDD −90…−100%) and the short
  leg is the least borrowable cohort on SET. h=5/21 negative net.

## How to verify

```
cd experiments/gold-thb-usd-causality
python3 research/set_daily_gainer_eval.py --from 2007-01-01 \
    --out ../../docs/reports --dump-masks
# compare docs/reports/set-daily-gainer-2026-12-15.json
```

Needs the gitignored `data/` panel — scp `set.csv`,
`set_pit_sectors.csv`, `set_pit_stocks/` from
`tony-dell:~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/data/`
plus a pandas/numpy venv. Committed on dispatch branch
`dispatch/20261215-235230-origin-2026-12-15-top-gainer-s` (063416a6b08);
not pushed.

lessons:
- Fixed-horizon event-study means overstate tradeable edge: the
  t+h live-mask survivor gate + compounding + overlapping runner
  events flatters multi-day holds ~3x. Always add a per-offset daily
  path profile (no endpoint gate) before claiming a spread.
- scp remote paths with `~` inside single quotes fail ("No such file
  or directory") — pass `$HOME/...` expanded locally or use the
  absolute path.
- pandas bool `.shift(1)` introduces NaN/object dtype — use
  `shift(1, fill_value=False)` before `.rolling().sum()` on masks.
- Regime gates in daily sims must use the regime lagged one day
  (position earns close(d-1)->close(d)); ungated lookahead inflates.
- `np.mean()` on NaN-containing masked arrays silently returns NaN —
  filter `np.isfinite` first (bit me on the first sim run).
