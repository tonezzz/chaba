# Point-in-Time (PIT) Backtest Checklist

A backtest is point-in-time when every decision at time *t* uses only
information that existed and was knowable at *t*. Violations inflate
results silently — a published naive-MTF-join study showed Sharpe
0.33 → 2.06 purely from look-ahead. Run this checklist before trusting
any backtest number in the trading labs
(`experiments/gold-thb-usd-causality/`).

## 1. Causal features

- [ ] Every feature at bar *t* uses only bars ≤ *t* (trailing
      `pct_change`, `rolling`, `median` — never centered, never
      `shift(-k)`).
- [ ] Resampled higher-timeframe bars are usable only **one bar after
      their period closes** — a weekly bar closing Friday is not known
      until after Friday's close. `live/mtf.py` implements this; see
      lesson `Education:Multi-Timeframe Trend Analysis (MTFA)`.
- [ ] Joins across series use bar **close time**, not bare date
      `ffill`, when the signal horizon is shorter than ~1 week.
      Cross-asset timezone caveat: SET closes 16:30 ICT, GC=F settles
      later — daily `ffill`-on-date pairing is an assumption, acceptable
      for 6m momentum, not for fast signals.

## 2. Execution realism

- [ ] Default fill convention is **signal-close** (you transact at the
      print that generated the signal) — mildly optimistic, uniform
      across variants so *relative* rankings survive.
- [ ] For absolute-return claims, re-run with `--fill next-open`
      (`research/set_backtest.py`): signal at close *i* fills at open
      *i+1*; entry day earns open→close, exit day earns
      prevclose→open. Verified by telescoping test (buy open → sell
      open reproduces exactly).
- [ ] Cost per side is applied per transition (currently 0.15% —
      ETF-like friction; revisit if the instrument becomes a
      single-stock or thin ETF).
- [ ] Live paper ledgers (`live/paper_trade.py`,
      `live/set_paper_trade.py`) mark close-to-close — correct for
      *signal-quality* tracking; treat their absolute P&L as
      close-fill convention, not tradable fills.

## 3. Universe / survivorship

- [ ] Index-level backtests (SET, SET50, MAI…) are immune — the index
      level exists regardless of constituents.
- [ ] **Stock-level backtests are NOT** — they require point-in-time
      constituent lists (who was in SET50 on date *t*, not today) AND
      delisting returns, or results are inflated by construction.
      Prerequisite card: `set-pit-constituents` (backlog).
- [ ] Corporate actions: splits/bonus issues must be adjusted or the
      price series is fictional around ex-dates.

## 4. Data integrity

- [ ] Prices are split/dividend adjusted as needed for the horizon.
- [ ] Missing bars are halts/hole days, not silently ffilled through —
      check `ffill` limits on thin series.
- [ ] Fundamentals (if ever used) are as-of: restated values leak the
      future; use first-published values only.

## 5. Statistical discipline

- [ ] Every added variant (vol overlay, MTF gate, sell-cap…) is a
      trial — in-sample best-looking results are hypothesis-generating
      only. Deflated-Sharpe / trial-count discipline applies.
- [ ] The OOS paper ledgers are the ground truth: daily signals logged
      on data that existed that day. Prefer them over any in-sample
      refinement.
- [ ] Minimum evidence before a v2 spec: a full OOS window, not a
      handful of trades (15 in-sample roundtrips proved nothing about
      the gold sell-cap).

## Where this lives

| Harness | PIT status |
|---|---|
| `research/set_backtest.py` | causal features ✓, `--fill next-open` ✓, index-level ✓ |
| `research/backtest.py` (gold) | causal ✓, close-fill only (xau_usd.csv is close-only — next-open needs GC=F open fetch, deferred) |
| `live/mtf.py` | HTF one-bar lag ✓ |
| `live/*_paper_trade.py` | OOS signal ledgers, close marks — ground truth for signals |
| stock-level work | **blocked on PIT constituents card** |
