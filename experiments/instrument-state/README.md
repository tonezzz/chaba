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
- `impulses.yaml` — event signatures: which event-store classes/subtypes
  push which dims, with magnitude/confidence/halflife.
- `state.py` — daily snapshot engine. Writes `out/state-<date>.json`,
  prints gauges, `--mddb` stores into MDDB `instrument-state`.

## Run

```bash
INSTRUMENT_DATA=../gold-thb-usd-causality/data \
INSTRUMENT_EVENTS=../event-store/events \
python3 experiments/instrument-state/state.py --asof 2026-12-28 --mddb
```

`--asof` defaults to today. `--impulse-window N` (default 60) controls
how far back event-store is scanned.

## Pilot scope (gold = `goldTHB`)

Dimensions: `xauusd_trend`, `thb_fx`, `real_rate_proxy`,
`positioning_cot`, `etf_flow`, `sentiment_news`, `domestic_premium`
(manual-only — the YLG/Paotang retail-premium dim Tony trades on).

Data: `experiments/gold-thb-usd-causality/data/` CSVs (xau_usd,
usd_thb, real10y, cot_gc, gld_flows, news_sentiment_xau_hist) +
`experiments/event-store/events/*.jsonl` as the impulse feed.

## Known gaps / next steps

- Event-store is SET-corporate-heavy; gold-relevant classes are sparse
  (first live catch: `central_bank_gold_sale` 2026-12-15). Macro feeds
  (FOMC/CPI/BOT) need a dedicated event source or signature widening.
- `domestic_premium` is writable but has no producer yet — needs a
  YLG/Paotang quote feed or manual entry habit.
- No backtest yet — gauges are descriptive. Before any signal claim,
  run the edge-exhaust gate ladder (cost + FDR + tournament).
- Weaviate leg (event-impulse embeddings → analogy retrieval) and
  Obsidian projection are designed but not built.
