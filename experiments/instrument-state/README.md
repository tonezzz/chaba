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
- `obsidian_sync.py` — Obsidian projection (OPS-3721); third exec of
  the daily job, `--push` rsyncs rendered notes to the idc03 vault.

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

## Obsidian contract (OPS-3721)

Two surfaces, two directions:

**READ — vault ← model.** `obsidian_sync.py --push` renders
`out/state-<date>.json` as `instrument-state/goldTHB.md` (YAML
frontmatter: dims map, gauges, as_of — Dataview-queryable) and rsyncs to
`idc03:~/CascadeProjects/chaba-vault/docs/ada-memory/instrument-state/`.
That folder is intentionally absent from
`ssot.apps.ada-memory-banks.yml`, so `ada-memory-sync` never pushes the
generated notes into Ada's MDDB banks.

Generated notes carry `subject: instrument-state` + `related:` so the
vault graph (`/#/graph`) shows a `subject:instrument-state` hub with
`goldTHB` ↔ `impulse-log-<date>` spokes — one impulse-log node per
snapshot, so the graph gains a day-node each morning.

**WRITE — model ← vault (manual impulses).** Tony's judgment enters as
first-class impulses:

1. In Obsidian, create `note/impulse-<instrument>-<yyyymmdd>-<slug>.md`
   — a **flat** `.md` directly inside `note/` (the vault→MDDB sync glob
   is non-recursive; subdirectories are invisible).
2. Frontmatter (only managed fields survive the sync):
   `kind: note`, `subject: instrument-impulse`, `status: active`,
   `source: manual`.
3. Body = free-text reasoning + one fenced block:

   ````markdown
   ```impulse
   instrument: goldTHB
   event_date: 2026-12-30
   signature: bot_cut          # optional — reuse impulses.yaml dims
   magnitude: 1.2              # optional overrides
   confidence: high
   halflife_days: 30
   dims: {thb_fx: 0.2}         # optional free-form deltas
   note: "BOT likely to cut in Feb"
   ```
   ````

4. Hourly `ada-memory-sync` on idc03 pushes the note to MDDB
   `ada-ha-bank-note-tony` on the **:11023 leader plane** (ada banks);
   the next `state.py` run reads it via `load_manual_impulses()`
   (`MDDB_BANKS_URL`, default :11023 — distinct from `MDDB_BASE_URL`
   :11027 where snapshots are written) and applies it as
   `tony.<signature|manual>` with `valid_at = event_date`.
5. Graph visibility: `subject: instrument-impulse` is the scanner's
   detection field, so impulse notes cluster under their own
   `subject:instrument-impulse` hub in the vault graph once ≥2 exist —
   keep that subject unchanged.

**Lifecycle:** retract by setting `status: retracted` (or `expired`)
in frontmatter. Deleting the vault file does **not** remove the MDDB
doc — the sync runs without `--delete-remote`, so remote-only docs
persist. `signature:` pulls dims/magnitude/confidence/halflife from
`impulses.yaml`; `dims:` merges free-form deltas on top.

## Known gaps / next steps

- `domestic_premium` ±1 mapping is a guess until premium_history.csv
  accumulates (~2 months for a z-score baseline).
- US CPI/NFP event catalog shipped (OPS-3722,
  `experiments/event-us-cpi-nfp-th/`) — lacks SET sector groups if an
  event-study `analyze.py` is wanted later.
- Manual impulses reach state.py only via MDDB — a vault edit made
  after ~06:15 ICT lands next morning (hourly sync cadence).
- Before any signal claim, survivors must pass the edge-exhaust gate
  ladder (cost + FDR + tournament).
