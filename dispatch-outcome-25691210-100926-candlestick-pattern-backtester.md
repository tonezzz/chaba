# Dispatch outcome — candlestick-backtester-tooling (OPS-2096)

## What changed

Committed `8b6e9291a3b` on `dispatch/25691210-100926-candlestick-pattern-backtester`:

- `scripts/candle-backtest.py` — candlestick pattern backtester, stdlib only.
  Yahoo chart API fetched in chunked `period1`/`period2` windows (~5y;
  verified `range=max&interval=1d` silently returns ~monthly samples),
  per-symbol JSON cache under `data/candle-backtest/` (gitignored).
  14 Nison-taxonomy patterns with simplified textbook definitions, 10-day
  momentum trend gate (bullish labels need downtrend, bearish need uptrend),
  forward-return edge vs all-days baseline at +5/+10/+20 trading days with
  Welch two-sample t-stat, 200-day-SMA regime split, anti-predictive flag
  at the headline horizon, `--json` export, `--tickers/--start/--end/
  --horizons/--sma/--refresh/--cache-dir` flags.
- `tests/test_candle_backtest.py` — 16 tests (all 14 detectors on synthetic
  bars incl. trend gating, Welch math, cache coverage, URL building). No
  network. All pass.
- `docs/ssot/jobs/experiments/2026-12-10-candlestick-backtester-tooling.yml`
  — jobs trail with method, verification numbers, and the Yahoo 400 gotcha.

## Important caveat

The card says "promote /tmp script" — the original
`/tmp/candle-backtest/backtest.py` lives on **tony-macbook, which was
offline** (tailscale last seen ~1d, ssh timed out). This is a clean-room
reimplementation from the methodology documented in lesson-552bed5c398b,
not a verbatim copy. If Tony wants the literal original committed instead,
the macbook needs to come online and the diff can be reconciled.

## Verification

- `python3 -m pytest tests/test_candle_backtest.py -q` → 16 passed.
- `python3 -m compileall` clean (repo-lint gate).
- Live end-to-end run, full default universe (12 SET .BK + 8 US,
  2000–2026, ~130k stock-days, 93s cold / 4s cached) **reproduces the
  lesson's verdict**:
  - Shooting Star +0.63% edge, t=+5.6 → anti-predictive (lesson: +0.83%, t=+4.7)
  - Dark Cloud Cover +0.62%, t=+2.4 → anti-predictive (lesson: +0.62%, t=+2.4)
  - Bearish Engulfing +0.31%, t=+2.6 → anti-predictive (lesson: +0.31%, t=+2.7)
  - Bullish Engulfing −0.29%, t=−2.0 → underperforms (lesson: −0.29%, t=−2.0)
  - Tweezer Bottom −0.44%, t=−3.9 → underperforms (lesson: −0.31%, t=−4.3)
  - Evening Star −0.74% at +20d, t=−2.0 → only real edge (lesson: −0.76%,
    t=−2.1 at +10d)
- Found + fixed live: Yahoo returns HTTP 400 for period windows entirely
  before a symbol's first trading day (PTTGC.BK, TOA.BK) — fetch now skips
  failed chunks and only errors when all chunks fail.

## How to verify

```
python3 scripts/candle-backtest.py                 # cached, ~4s
python3 scripts/candle-backtest.py --refresh       # refetch all (~90s)
python3 scripts/candle-backtest.py --tickers SPY --start 2020-01-01
python3 -m pytest tests/test_candle_backtest.py -q
```

## Not done (card optional follow-ups)

Bulkowski-exact definitions, transaction costs, Thai small-cap universe —
left for future cards if wanted.

lessons:
- tony-macbook was offline during this dispatch — "promote /tmp script"
  cards should expect clean-room reimplementation from the documented
  method when the source host is unreachable; say so in the outcome.
- Yahoo chart API 400s on period1/period2 windows entirely before a
  symbol's first trading day — chunked fetchers must skip failed chunks,
  not abort the symbol.
- `range=max&interval=1d` on the Yahoo chart API returns ~monthly samples;
  only explicit period1/period2 gives daily bars.
- Python `global` must precede any use of the name in the function —
  argparse defaults referencing the constant broke compile until refactored
  to a parameter.
