# instrument-state — pilot (gold)

Multidimensional instrument state model (card OPS-3666; catalog:
wiki `Reports:Instrument State Vector — Idea Catalog`, pageid 1596).

Each instrument is a point in a D-dimensional state space. Autonomous
dimensions are computed from data; events act as **impulses** that push
dimensions and decay exponentially; gauges project the vector into
readable signals.

```
state(dim, t) = clamp( autonomous(dim, t) + Σ impulse(dim, t) )
impulse contribution = delta × magnitude × confidence × 0.5^(age/halflife)
```

## Files

- `dimensions.yaml` — dimension registry. Every dim must be computable
  or `writable: true` (manual/`source: tony` channel).
- `impulses.yaml` — three blocks:
  - `signatures:` event→dim mappings for event-store + macro catalogs
    (`experiments/event-*/catalog/events.jsonl`: FOMC, BOT, EIA, SET50,
    stimulus, …). `match` selects class/subtype/direction.
  - `derived:` data-derived impulses (OPS-3720) — extreme feed stats
    synthesize impulses with no catalog needed. See comment block in
    the file for `stat` kinds and trigger semantics.
  - manual impulses bypass matching entirely (`source: tony`).
- `state.py` — daily snapshot engine. Writes `out/state-<date>.json`,
  prints gauges, `--mddb` stores into MDDB `instrument-state`.
- `backtest.py` — point-in-time replay → `out/backtest-<date>.{json,md}`
  (gauge/dim IC vs forward XAU +5d/+20d). Monthly timer
  `instrument-state-backtest` (1st of month 08:30 ICT).
- `weaviate_index.py` — indexes impulse episodes into Weaviate
  `InstrumentImpulse` (idc02:8084) for analogy retrieval; runs as
  second exec of the daily job.

## Run

```bash
INSTRUMENT_DATA=../gold-thb-usd-causality/data \
INSTRUMENT_EVENTS=../event-store/events \
python3 experiments/instrument-state/state.py --asof 2026-12-28 --mddb
```

`--asof` defaults to today. `--impulse-window N` (default 60) controls
how far back event-store/catalog/derived events are scanned. Impulses
with weight < 0.01 are dropped as fully decayed.

## Pilot scope (gold = `goldTHB`)

Dimensions: `xauusd_trend`, `thb_fx`, `real_rate_proxy`,
`positioning_cot`, `etf_flow`, `sentiment_news`, `domestic_premium`
(scraped live from goldtraders.or.th bar midpoint vs XAU×USDTHB implied;
history accumulates in `out/premium_history.csv`).

Data: `experiments/gold-thb-usd-causality/data/` CSVs (xau_usd,
usd_thb, real10y, cot_gc, gld_flows, news_sentiment_xau*) +
`experiments/event-store/events/*.jsonl` + `experiments/event-*/catalog/`
as impulse feeds.

## Backtest verdict (2026-12-30, PR #518)

302 weekly snapshots 2021→2026: composite/macro_tailwind/real_rate_proxy/
crowdedness show IC20 ≈ 0.12–0.17, nothing at 5d. **Features/regime
overlay, not signals** — consistent with the signal-geometry program.
Caveat: bull-market beta inflates ICs. Rerun monthly via the timer;
feed fixes (etf_flow z-score, live sentiment) landed 2026-12-30 so the
next run's numbers will shift.

## Known gaps / next steps

- `domestic_premium` ±1 mapping is a guess until premium_history.csv
  accumulates (~2 months for a z-score baseline).
- Manual-impulse input channel + Obsidian projection: card OPS-3721
  (input contract = notes in the ada-memory vault → MDDB → state.py).
- US CPI/NFP event catalog missing: card OPS-3722.
- Before any signal claim, survivors must pass the edge-exhaust gate
  ladder (cost + FDR + tournament).
