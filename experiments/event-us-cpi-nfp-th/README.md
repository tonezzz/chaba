# event-us-cpi-nfp-th — US CPI + NFP release catalog (OPS-3722)

Sibling of `event-us-fomc-th` / `event-bot-rates-th`. Monthly US macro
releases that move goldTHB state — the two biggest scheduled prints
that had no impulse feed.

## catalog/events.jsonl

139 events, 2021-01 → 2026-12:

- `cpi_release` × 68 — BLS CPI, 08:30 ET (headline MoM + YoY recorded)
- `nfp_release` × 71 — BLS Employment Situation, 08:30 ET (change in
  thousands)

Fields: `id`, `date` (ET release date), `type`, `period` (reference
month), `direction` (hot|cold|inline), `direction_method`,
`surprise_*`, `actual_*`, `forecast_*` (where consensus exists), `note`.

## Direction semantics

`hot` = stronger-than-expected, `cold` = weaker-than-expected,
`inline` = in-line. Two methods, stamped per event:

- **`consensus`** (127 events) — Investing.com Economic Calendar
  snapshot (via `superpilot69/fred-us-macro-open-data`): the source's
  own `actualToForecast` label matched to the release date ±4d.
  Coverage ends ~2026-05.
- **`trend_proxy`** (12 events, all 2026H2) — no consensus coverage;
  surprise vs trailing-12-print median, band = max(0.5·MAD, eps).
  Cruder — treat these as soft labels.

## Sources / rebuild

`sources/ziplime_macro_events.csv` — ZipLime/us-economic-events (HF):
embargo-read release timestamps + actuals (CPI_ALL_MOM, CPI_ALL_YOY,
NONFARM_PAYROLLS_CHANGE), coverage through Dec-2026.
`sources/consensus_occurrences.csv` — Investing.com calendar snapshot.

```bash
python3 build_catalog.py   # rewrites catalog/events.jsonl
```

## Consumers

- `experiments/instrument-state/state.py` loads `event-*/catalog/
  events.jsonl` as impulse candidates; `impulses.yaml` signatures
  `cpi_hot/cpi_cold/nfp_hot/nfp_cold` map direction → dim deltas
  (hawkish hot prints push real_rate_proxy/xauusd_trend negative).
- No `groups` sector baskets (unlike event-us-fomc-th) — v1 scope is
  the instrument-state impulse feed; a SET event-study analyze.py is
  future work if wanted.
