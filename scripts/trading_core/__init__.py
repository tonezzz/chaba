"""trading_core — shared library for the chaba trading system.

One importable home for the pieces that were previously copy-pasted or
spec-loaded across ~90 scripts (card OPS-3707 / trading-system
restructure):

  market_data  — Yahoo HTTP primitives, daily-bar fetchers with disk
                 cache (candle bars; vi-backtest timeseries+div bars)
  ledger       — journal.jsonl / marks.jsonl / state.json read-write
                 helpers (single-writer semantics preserved)
  registry     — strategy-registry.json loader + status queries

Import convention: scripts/*.py get this package free via sys.path[0];
experiments/ modules add the repo's scripts/ dir to sys.path once
(see experiments/trading-strategy-eval/shadow_alerts.py).
"""

__version__ = "1.0.0"
