# Neglect/Liquidity — TRUE point-in-time universe rescore

Card: `neglect-pit-universe-rescore`. Date: 2026-12-14.
Research-only — live OOS paper ledgers untouched.

> **Update 2026-12-14 (card `trading-data-quality-execution-realism`,
> missing-close policy v3):** this report's numbers were produced under
> the legacy missing-close behavior. The PIT artifacts were re-scored
> under `basket-position-ledger/v3` the same day: SET100 PIT
> **−22.87%** / Sharpe −0.03 (was −23.54% / −0.04), SET50 PIT
> **−1.22%** / 0.08 (unchanged), current-constituent SET100
> **+586.87%** / 1.06 (was +650.5% / 1.11). **The collapse verdict is
> unchanged** — see `docs/reports/trading-strategy-eval/
> data-quality-execution-realism.md` and `pit-scorecard.json`.

## Question

The Wave-1 Neglect/Liquidity God scorecard (current constituents only)
showed **+650.5% / Sharpe 1.11** on SET100 and **+267.3% / 0.77** on
SET50 sensitivity over 2016-01-04 → 2026-12-11 — by far the strongest
basket candidate, verdict `paper`. The registry's own
`survivorship_caveat` said to treat absolute returns as an upper bound
until the PIT layer landed. OPS-2289 delivered that layer
(`set_constituents_pit.csv` + `set_pit_stocks/`); the mom6 factor was
already shown to collapse under it (2026-12-13 report). This run
re-scores **neglect-liquidity** — the liquidity-ascending bottom-10
basket — on the same true PIT universe.

## Method

`experiments/trading-strategy-eval/score_wave1_pit.py` — identical
selection rules to `score_wave1.py`/`strategy-registry.json`
`exact_rules` (trailing median daily turnover `close*volume`, 252d
window / 126 min periods, bottom-10 ascending at each month-end close,
equal weight, drift, 0.15% × turnover, flat when <1 eligible) with the
same two PIT gates `live/set_pit_factor_paper.py` used for mom6:

- **membership**: `members_on(index, date)` from
  `data/set_constituents_pit.csv` (SET100 primary, SET50 sensitivity)
- **liveness**: raw series must have a row within 45 days
- **delisting**: ffill freeze at last close, drop at next rebalance
  (generous; only 89/54,025 held-name path rows were ever ffilled, so
  the convention is immaterial here too)

Window 2016-01-04 → 2026-12-11, warmup 2y, bench = matching index CSV.
Selection spot-verified at 2018-06-29: picks equal the true bottom-10
turnover among live SET100 members.

## Results — side by side

| universe | total ret | CAGR | Sharpe | maxDD | bench ret | bench Sharpe | excess |
|---|---|---|---|---|---|---|---|
| SET100 **current** constituents | **+650.5%** | +20.2% | **1.11** | −63.7% | +18.3% | 0.18 | +632.2pp |
| SET50 current (sensitivity) | +267.3% | +12.6% | 0.77 | −38.5% | +23.2% | 0.20 | +244.1pp |
| **SET100 PIT** (this run) | **−23.5%** | −2.4% | **−0.04** | −61.4% | +18.3% | 0.18 | −41.9pp |
| **SET50 PIT** (this run) | **−1.2%** | −0.1% | **0.08** | −52.6% | +23.2% | 0.20 | −24.4pp |

Artifacts: `docs/reports/neglect-liquidity-pit-universe-2026-12-14/`
(`pit-scorecard.json`, both ledgers, PIT basket position
lots/paths/episodes, `pit-oracle-replay.json`,
`pit-oracle-episodes.csv`). Ledgers from the compute run are in
`/tmp/pit-neglect-out/` on tony-dell.

## Basket-Oracle capture (PIT)

Canonical closed-position episodes, same machinery as
`oracle_replay.py` (0.15%/side net):

| lane | episodes | actual median | hindsight oracle median | capture median | constrained capture median |
|---|---|---|---|---|---|
| current SET100 (canonical, 2026-12-14) | 59 | +10.78% | +59.52% | **+24.02%** | +86.56% |
| **PIT SET100** | 175 | **−2.91%** | +21.49% | **−21.76%** | +83.22% |
| **PIT SET50** | 91 | −1.06% | +23.63% | −10.86% | +78.22% |

PIT capture turns **negative** — the strategy doesn't just earn less,
it picks positions whose hindsight oracle was positive while actual
went backwards (median hindsight regret +24.5pp on SET100 PIT).

## Why it collapsed — mechanism, verified

Not "dead names dragged it down" (non-current-name episodes median
−3.1% vs −2.5% for current names on SET100 PIT — similar). The real
mechanism is **lookahead through non-membership**:

- The current-constituent backtest's biggest episode is **JTS
  +19,158% (2016-02 → 2022-05)**. JTS only became a SET100 member on
  **2025-01-01** — the entire moonshot happened while it was a
  non-member. The PIT basket literally cannot hold it then.
- **RCL +857% (2016 → 2021)**: member 2005–2010, out until 2022 —
  the backtest held it through a non-member window.
- BA / THCOM / ICHI show the same pattern (member gaps inside their
  big runs).

So the +650% wasn't a neglect premium — it was the backtest trading
today's winners before they were eligible, plus holding names through
windows when they weren't in the index. On true membership the
bottom-turnover basket is a **loser** (−23.5% vs +18.3% bench).

## Verdict recommendation

**Collapses.** +650.5%/Sharpe 1.11 → −23.5%/−0.04 (SET100 PIT),
+267.3%/0.77 → −1.2%/0.08 (SET50 PIT); Oracle capture +24.0% →
−21.8% median. Same failure mode as stock-mom6 (`p-it-artifact`).
Recommendation: demote `neglect-liquidity` out of `paper-priority`
(retire or respec — e.g. PIT-native liquidity *premium* tests that
rank across ALL listed names, not index members, are a different
strategy). Raised as a board request on the card; registry updated
with the survivorship-adjusted numbers either way.

## Caveats

- Exit-at-last-close is generous for true delistings, but the freeze
  path was almost never exercised (89/54k rows) — immaterial.
- Turnover = close×volume; no bid/ask spread (registry execution note).
- 45-day liveness and month-end rebalance conventions unchanged from
  the mom6 PIT run.
