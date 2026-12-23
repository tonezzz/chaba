# Scheduled-event pre-positioning backtest — does any rule survive costs + placebo?

**Date:** 2026-12-18 · **Card:** lab-backtest-harness-preposition
**Trigger:** Tony-approved sequence (chat 2026-12-18) — "backtest is the
bridge from measurement to strategy." The event-calendar study proved
timing for 4 scheduled classes but found no pre-event CAR drift; this
card builds the generic trade-level harness and asks the direct
question: does ANY pre-registered pre-positioning rule survive
transaction costs and a placebo screen?

## TL;DR — VERDICT: NULL (no robust survivor)

- **50 pre-registered rules scored, 200-draw placebo each. 2 nominal
  survivors — both fail scrutiny.** `bot_mpc_autos_pre` (n=14 trades,
  p_beat=0.063) and `motor_show_electronics_pre` (n=8, p_beat=0.078).
  Neither survives a Bonferroni-style family correction (α=0.10/50 =
  0.002), and both are fragile: the autos rule's edge over a same-window
  SET50 buy-and-hold is +0.07%/trade (noise), and the motor-show rule's
  mean is carried by a single +23% event (2020-12-02, COVID recovery);
  ex-that-event mean drops to +1.2%/trade with n=7.
- **The stronger finding runs the other way: 19/50 rules
  significantly UNDERPERFORM their placebo windows** (p_beat > 0.90).
  bot_mpc is the extreme — median p_beat ≈ 0.995 across all five
  baskets, i.e. real BOT-MPC windows lose to random same-geometry
  windows ~99.5% of the bootstrap. Scheduled-event windows are
  adversely selected for long entries after ~0.70% round-trip costs.
- **Honest read:** at current event counts (motor_show n=8–9,
  set_index_review n=10, bot_mpc n=37–38 but basket-limited) the
  scheduled-event pre-positioning lane is retired cheaply — the
  machinery (`backtest.py`, rules file, placebo design) stays and can
  re-score as the calendar accumulates. A "fade the event window"
  (short-into-event) variant is the natural follow-up hypothesis but is
  out of scope here (long-only v1; SET short-sale constraints).

## Method

Script: `experiments/fdi-sector-impact/backtest.py` (stdlib +
pandas/numpy/yaml; `.venv` in the experiment dir). Rule spec:
`{id, class, basket, market, entry_offset_days, exit_offset_days,
direction}` — entry/exit are offsets in **trading days** from the
event's t0 (first trading day ≥ event date); `direction: long` only in
v1. Basket = equal-weight mean of daily total returns over
`sector_map.yml` members + composite `petrochem_utilities` (IRPC IVL
PTT PTTEP PTTGC TOP BCP) + single-ticker `SET` (SET index proxy).

**Costs (TH, per side):** commission 15bps + spread 15bps; sell side
adds 10bps STT → buy_frac 0.30%, sell_frac 0.40% ≈ **0.70% round
trip**, applied to every position open/close. Bench = SET50 index
buy-and-hold over the same span (proxy for the liquid broad-market
vehicle; disclosed approximation — a real implementation would hold
the index or a SET50 ETF).

**Rule batch (pre-registered):**
`experiments/fdi-sector-impact/research/backtest_rules_scheduled.yml`
— committed before the run. PRIMARY family: 4 TH scheduled classes
(`bot_mpc`, `set_index_review`, `motor_show`, `moc_trade_monthly` —
timing proven per OPS-2617 / event-calendar study) × 5 baskets × 2
entry timings (enter t−5 exit t0+5; enter t0 exit t0+5) = 40 rules.
SECONDARY: `fomc` → TH transmission, 10 rules (`market: th` override —
US event dates traded on TH prices; hypothesis, not confirmation).
50 rules total, all reported below.

**Placebo (per rule, 200 draws, seed 7):** random anchor trading days
get the SAME window geometry and cost model. Three design fixes were
needed for a fair pool (all recorded per-rule as `placebo_excl_td`):

1. **Scorable-window pre-filter** — anchors are restricted to windows
   where the basket has finite daily returns for every held day. Without
   this, ~30% of draws silently died on recently-listed basket members
   and placebo pools shrank below n=200.
2. **Era matching** — anchors restricted to the real events' t0 span
   ±60 trading days. Naive draws across full history (1975+) are
   era-mismatched: electronics/auto baskets only exist post-~2017.
3. **Exclusion tiers** — anchors within ±N trading days of any
   same-class event t0 are excluded (non-event pool), N relaxed
   40→10→0 when the pool is too small (dense-class fallback per the
   `event_calendar.py` all-days precedent; recorded per rule).

**Survival screen:** one-sided `p_beat` = fraction of bootstrap
placebo means ≥ real mean-net < 0.10 **AND** real mean net > 0 — the
spec's "real must beat placebo" semantics. (A two-sided `placebo_p` is
also recorded: rules that significantly *underperform* placebo get
small `placebo_p` but correctly fail the `mean>0` + `p_beat` gates.)

## Results — all 50 rules

Sorted by `p_beat` (lower = real windows beat placebo more often).
`n_tr` = scored trades, `n_sk` = class events skipped (no basket
coverage), `net/tr` = mean net P&L per trade, `plac/tr` = placebo mean,
`p_beat` = one-sided p, `exc/bnch` = mean excess vs SET50 same windows,
`tot_ret` = compounded rule return over the event span, `surv` =
survives screen.

| rule_id | n_tr | n_sk | net/tr | plac/tr | p_beat | exc/bnch | tot_ret | sharpe | surv |
|---|---|---|---|---|---|---|---|---|---|
| bot_mpc_autos_pre | 14 | 24 | +0.46% | −1.45% | 0.063 | +0.07% | +5.1% | 0.05 | **Y** |
| motor_show_electronics_pre | 8 | 1 | +3.92% | +0.66% | 0.078 | +3.93% | +33.3% | 0.22 | **Y** |
| bot_mpc_autos_t0 | 14 | 24 | −0.01% | −1.24% | 0.097 | +0.66% | −0.9% | 0.00 | n |
| moc_trade_monthly_electronics_pre | 57 | 0 | −1.22% | −2.12% | 0.146 | −1.00% | −64.7% | −0.15 | n |
| motor_show_SET_t0 | 8 | 1 | −0.24% | −0.94% | 0.177 | −0.75% | −2.1% | −0.06 | n |
| set_index_review_electronics_t0 | 10 | 1 | +0.68% | −0.89% | 0.196 | +0.83% | +6.1% | 0.07 | n |
| set_index_review_autos_t0 | 5 | 6 | +0.46% | −0.90% | 0.225 | +1.38% | +1.8% | 0.04 | n |
| motor_show_electronics_t0 | 8 | 1 | +0.97% | −0.34% | 0.248 | +0.47% | +7.0% | 0.08 | n |
| fomc_petrochem_utilities_t0 | 94 | 3 | −0.85% | −1.07% | 0.271 | −0.59% | −57.7% | −0.33 | n |
| set_index_review_autos_pre | 4 | 7 | +0.08% | −1.17% | 0.317 | +2.11% | −0.2% | 0.00 | n |
| set_index_review_electronics_pre | 10 | 1 | +0.76% | −0.67% | 0.325 | +1.38% | +6.8% | 0.06 | n |
| motor_show_petrochem_utilities_t0 | 8 | 1 | −0.23% | −0.65% | 0.378 | −0.74% | −2.4% | −0.03 | n |
| motor_show_petrochem_utilities_pre | 8 | 1 | −0.89% | −1.38% | 0.401 | −0.88% | −7.5% | −0.08 | n |
| fomc_autos_pre | 19 | 78 | −0.66% | −0.79% | 0.427 | −1.21% | −14.7% | −0.05 | n |
| moc_trade_monthly_autos_pre | 29 | 28 | −0.58% | −0.71% | 0.461 | −0.55% | −20.2% | −0.08 | n |
| set_index_review_operations_t0 | 10 | 1 | −0.70% | −0.76% | 0.482 | −0.55% | −7.1% | −0.13 | n |
| motor_show_SET_pre | 8 | 1 | −0.46% | −0.21% | 0.562 | −0.45% | −3.8% | −0.07 | n |
| motor_show_autos_t0 | 2 | 7 | −1.18% | −0.84% | 0.562 | −2.11% | −2.4% | −0.06 | n |
| fomc_petrochem_utilities_pre | 94 | 3 | −0.55% | −0.43% | 0.594 | −0.49% | −46.8% | −0.15 | n |
| motor_show_operations_pre | 8 | 1 | −1.18% | −0.97% | 0.600 | −1.18% | −9.3% | −0.15 | n |
| motor_show_operations_t0 | 8 | 1 | −1.26% | −1.03% | 0.613 | −1.76% | −9.8% | −0.24 | n |
| fomc_autos_t0 | 19 | 78 | −1.00% | −0.76% | 0.629 | −0.72% | −18.8% | −0.11 | n |
| moc_trade_monthly_autos_t0 | 30 | 27 | −1.37% | −0.81% | 0.789 | −1.33% | −36.4% | −0.24 | n |
| motor_show_autos_pre | 2 | 7 | −2.52% | −0.94% | 0.692 | −3.72% | −5.0% | −0.10 | n |
| set_index_review_petrochem_utilities_t0 | 10 | 1 | −0.96% | −0.46% | 0.695 | −0.81% | −9.6% | −0.15 | n |
| set_index_review_operations_pre | 10 | 1 | −2.00% | −1.34% | 0.737 | −1.37% | −19.1% | −0.27 | n |
| fomc_electronics_pre | 94 | 3 | −0.53% | −0.07% | 0.780 | −0.46% | −55.9% | −0.09 | n |
| set_index_review_SET_t0 | 10 | 1 | −1.00% | −0.51% | 0.787 | −0.85% | −9.8% | −0.25 | n |
| moc_trade_monthly_electronics_t0 | 57 | 0 | −1.89% | −1.24% | 0.873 | −1.73% | −72.4% | −0.25 | n |
| set_index_review_SET_pre | 10 | 1 | −1.84% | −0.60% | 0.893 | −1.21% | −17.1% | −0.33 | n |
| set_index_review_petrochem_utilities_pre | 10 | 1 | −2.30% | −0.35% | 0.904 | −1.68% | −21.1% | −0.23 | n |
| bot_mpc_electronics_t0 | 37 | 1 | −0.55% | +0.91% | 0.907 | +0.00% | −22.4% | −0.08 | n |
| moc_trade_monthly_petrochem_utilities_pre | 57 | 0 | −0.57% | +0.15% | 0.925 | −0.35% | −31.5% | −0.13 | n |
| moc_trade_monthly_petrochem_utilities_t0 | 57 | 0 | −0.79% | −0.33% | 0.929 | −0.64% | −38.7% | −0.26 | n |
| fomc_operations_t0 | 94 | 3 | −1.03% | −0.60% | 0.940 | −0.77% | −63.0% | −0.49 | n |
| bot_mpc_electronics_pre | 37 | 1 | +0.21% | +2.85% | 0.946 | +0.24% | +0.3% | 0.03 | n |
| fomc_operations_pre | 94 | 3 | −1.28% | −0.66% | 0.951 | −1.21% | −71.7% | −0.48 | n |
| fomc_SET_pre | 94 | 3 | −0.90% | −0.47% | 0.958 | −0.84% | −58.7% | −0.46 | n |
| fomc_SET_t0 | 94 | 3 | −0.99% | −0.66% | 0.961 | −0.73% | −61.2% | −0.66 | n |
| moc_trade_monthly_operations_t0 | 57 | 0 | −0.97% | −0.43% | 0.988 | −0.82% | −43.5% | −0.39 | n |
| moc_trade_monthly_operations_pre | 57 | 0 | −1.21% | −0.32% | 0.990 | −1.00% | −51.4% | −0.37 | n |
| bot_mpc_operations_pre | 37 | 1 | −1.27% | +0.47% | 0.995 | −1.24% | −39.2% | −0.29 | n |
| bot_mpc_operations_t0 | 37 | 1 | −1.67% | −0.46% | 0.997 | −1.12% | −46.9% | −0.55 | n |
| bot_mpc_SET_t0 | 37 | 1 | −1.23% | −0.04% | 0.998 | −0.69% | −37.3% | −0.46 | n |
| bot_mpc_petrochem_utilities_t0 | 37 | 1 | −1.09% | +1.09% | 0.999 | −0.54% | −34.9% | −0.25 | n |
| moc_trade_monthly_SET_t0 | 57 | 0 | −0.89% | −0.31% | 1.000 | −0.74% | −40.7% | −0.44 | n |
| bot_mpc_SET_pre | 37 | 1 | −0.82% | +1.42% | 1.000 | −0.78% | −26.9% | −0.23 | n |
| bot_mpc_petrochem_utilities_pre | 37 | 1 | −0.78% | +3.70% | 1.000 | −0.75% | −27.9% | −0.14 | n |
| moc_trade_monthly_SET_pre | 57 | 0 | −0.95% | +0.02% | 1.000 | −0.74% | −43.2% | −0.37 | n |

Full machine-readable output (gitignored):
`experiments/fdi-sector-impact/data/bt_sched_rules.csv` (per-rule
metrics incl. `placebo_p`, `placebo_p_beat`, `placebo_excl_td`,
`survives`), `bt_sched_trades.csv` (per-event P&L), `bt_sched_daily.csv`
(equity curves), `bt_sched_placebo.csv` (placebo draws),
`bt_sched_skips.csv` (skipped events + reason), `bt_sched_summary.json`.

## Why the two nominal survivors don't count

1. **`bot_mpc_autos_pre`** — n=14 of 38 class events (24 skipped: the
   autos basket's members only have continuous coverage from ~2024).
   Mean net +0.46%/trade vs placebo −1.45%, p_beat=0.063 — but excess
   vs a same-window SET50 buy-and-hold is **+0.07%/trade**, i.e. the
   rule adds essentially nothing over holding the index through the
   same windows. Hit rate 64% on 14 trades; total_ret +5.1% vs bench
   +203% over the span.
2. **`motor_show_electronics_pre`** — n=8 (motor show is annual).
   Mean +3.92%/trade is carried by the 2020-12-02 event (+23.0% net —
   post-COVID electronics rally). Ex-2020 mean = +1.19%/trade, n=7,
   two of seven trades negative. p_beat=0.078 clears the unadjusted
   0.10 bar but not any family-wise correction; the placebo pool for
   this rule is small (era-matched to 8 events ±60td).

Under Bonferroni (α=0.002) **zero** rules survive; under a lenient
Benjamini-Hochberg at q=0.10 the two above still rank only marginally
and both fail the fragility checks above.

## The asymmetric finding worth keeping

p_beat > 0.90 for 19/50 rules — real scheduled-event windows lose to
matched random windows more often than not. By class (median p_beat,
pre-timing): bot_mpc ≈ 0.994, moc_trade_monthly ≈ 0.925,
set_index_review ≈ 0.74–0.89, fomc ≈ 0.78–0.96, motor_show ≈ 0.38–0.60
(no consistent direction). Interpretation: these windows concentrate
volatility; a 0.70% RT cost model plus any post-event give-back turns
the average window negative vs unconditional drift. This is the
trade-level confirmation of the event-calendar CAR NULL ("apparent
FOMC drift is unconditional volatility") — and it suggests the
inverse hypothesis (**short/underweight into scheduled events**) as a
*separately pre-registered* follow-up, not a rescue of this batch.
SET shorting constraints and the basket's unshortable constituents
make that non-trivial; it belongs on the board if pursued.

## Rescore leg (OPS-2643 hypothesis accumulation)

`research/event_news_study.py` gained `--rescore`: after the normal
run it appends a dated snapshot (pool size, per-market td coverage,
n_events, n_links, n_scored, verdict, full hypothesis stats) to
gitignored `data/event_news_study_history.jsonl` — a time series the
lane can trend as the candidate pool matures (~8wk of feeds).
Verified end-to-end in this worktree: pulled the live pool
(7,441 records via board-api `/news-candidates`), fetched US prices,
ran `--rescore` → 251 events, 773 links, 20 scored, snapshot appended
with clean numeric types.

Job declared in `docs/ssot/infrastructure/ssot.jobs.yml` as
`news-event-rescore` (host idc03, `*-*-01 07:30`, persistent,
30m timeout). Unit rendered via `render-jobs.py --host idc03 --ids
news-event-rescore` and installed on idc03 by scp to
`~/.config/systemd/user/` + `daemon-reload` + `enable --now`
(render-jobs `--install` is local-only; the idc03 served checkout
doesn't carry the new job declaration until merge+pull). Evidence:
`systemctl --user list-timers` on idc03 shows the timer active, next
fire **2027-01-01 07:33 +07**; a manual `start` confirms the
`ConditionPathExists` gate skips cleanly until
`research/event_news_study.py` lands in the served checkout
(post-merge pull). Exec self-heals deps: ensures `.venv` + scipy
(served venv lacked scipy — found during install verification) and
probes `--rescore` support so a pre-merge checkout degrades to a
plain study run. **tony-dell intentionally not declared**: the
candidate pool is gitignored and lives only in the idc03 served
checkout; a dell unit would score an empty pool.

## Multiple-testing note

50 rules × (per-trade bootstrap + equity metrics) — all p-values
unadjusted; the survival screen is the pre-registered gate. With 50
trials, ~5 false survivors expected at α=0.10 even under the null;
the observed 2 are within that expectation, and both fail fragility
checks. The p_beat>0.90 underperformance cluster (19 rules) is *not*
a multiple-testing artifact — it's a consistent directional result
across classes.

## Reproduce

```bash
cd experiments/fdi-sector-impact
uv venv .venv && uv pip install --python .venv/bin/python \
    pandas numpy pyyaml scipy
# data/set_stocks/*.csv must be populated (fetch_set_archive.py --refresh)
# data/moc_trade_releases.csv via fetch_moc_trade.py releases leg
.venv/bin/python backtest.py \
    --rules research/backtest_rules_scheduled.yml \
    --placebo 200 --seed 7 --out bt_sched
# outputs: data/bt_sched_{rules,trades,daily,placebo,skips}.csv + _summary.json
```

Rescore: `.venv/bin/python research/event_news_study.py --rescore`
(needs `data/news_candidates.jsonl` — pull from board-api
`/news-candidates?state=all&limit=500&offset=N` on idc03; gitignored,
live-only).
