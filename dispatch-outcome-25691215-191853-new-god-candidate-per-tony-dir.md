# Dispatch outcome — god-pit-native-liquidity-premium (attempt 2026-12-15 19:18)

**no-op: research already delivered and card already closed.** This dispatch
was queued at 19:17 before merge-sweep auto-closed the card at 19:18
(`verified — auto-closed (column -> done)`).

## Verification of upstream state (HEAD 2e518f4d8cb)

- `experiments/trading-strategy-eval/strategy-registry.json`:
  `god-pit-liquidity-premium` registered, `status: "reject"`,
  registered 2026-12-15, card `god-pit-native-liquidity-premium`.
- Report: `docs/reports/2026-12-15-god-pit-liquidity-premium.md`
  (method, raw + corporate-action-scrubbed results, floor sensitivity,
  subperiods, Oracle replay summary).
- Artifacts: `docs/reports/god-pit-liquidity-premium-2026-12-15/` (raw)
  and `...-2026-12-15-scrub/` — scorecard JSON, EW/median bench CSVs,
  per-variant ledgers, basket position episodes/lots/paths, Oracle
  replay JSON.
- Wiki benchmark refresh: `docs/ssot/jobs/trading/2026-12-15-god-benchmark-wiki-refresh.yml`
  covers the god-pit row.
- Verdict: **reject** — scrubbed decile +75.8% vs EW bench +2.4% but
  Sharpe 0.40, and the premium does NOT survive executable-size gates
  (1M THB/day floor -> ~bench). Raw +756% headline was unadjusted-price
  corporate-action contamination.

## What changed in this session

Nothing but this outcome doc. No code/data touched; nothing pushed.

## Verify

- `grep -A5 '"id": "god-pit-liquidity-premium"' experiments/trading-strategy-eval/strategy-registry.json`
- Card column on the board: `done` (auto-closed 19:18 by merge-sweep).

lessons:
- Dispatches can be queued after merge-sweep auto-closes the card; always check card `column` + recent comms before redoing work.
- The god-pit deliverables (registry entry, scrubbed report/artifacts, wiki-refresh job) are all on origin/master since 16:46 — three later dispatch attempts were pure verification/no-op cycles.
