# Dispatch outcome — ops-incident-analog-matcher (OPS-2559)

**Session:** 25691218-175613-tony-idea-2026-12-15-expanded- (tony-dell)
**Branch:** dispatch/25691218-175613-tony-idea-2026-12-15-expanded-
**Commits:** 8f11d4bcaa8 (pipeline+report), 5ab986c9cf0 (jobs trail)

## What was delivered

`experiments/incident-matcher/` — the full analog event-trading
pipeline from the card spec:

- `matcher.py` — OPS-2558-schema fingerprint {event_type, geo_region,
  severity, exposure, regime, kind}; catalog adapters for tech-shock
  (96 US events), FDI TH/US (38), MOC-trade macro (58), news (5), and a
  documented geopolitical contract slot for OPS-2558 (still backlog —
  its catalog does not exist yet); weighted k-NN analog retrieval
  (type-dominant, point-in-time); TH/US price+basket panels;
  groups.yaml ownership overlay.
- `theories.yml` — 12 hypothesis patterns with per-cell walk-forward
  promotion thresholds; OPS-2558 H1–H7 slots reserved.
- `run_backtest.py` — walk-forward replay: 197 events → 1,320
  candidates → PROVED gate (trailing stats over fully-resolved prior
  trades only) → 163 taken trades / 78 events → placebo comparison.
- `entry_timing.py` + decay scan — wave-riding rules measured:
  longs must enter ≤t0+1 (edge decays ~60% by lag2); fades enter t0+1,
  ride ~+20d.
- `playbooks.yml` (generated, committed) — proved-cell catalog.
- `docs/reports/incident-analog-matcher-2026-12-18.md` — full report.
- `docs/ssot/jobs/experiments/2026-12-18-incident-analog-matcher.yml` —
  session trail.

## Result (honest)

Mechanically validated, economically thin — paper-track only, as the
card demanded. Taken portfolio: per-event +0.57% mean net excess,
hit 62.8%, regime-dependent (2021–22 negative). Two paper-forward
cells: `fdi-th-inbound-fade × power` (+2.67%/trade, t=3.11, hit 90%,
placebo edge +8.5%, n=18 candidates) and `ts-announcer-fade` US
(+1.91%, placebo edge +2.9%). Killed by the walk-forward gate itself:
`ts-peer-long` (−1.26% — CAR-window significance does not survive a
t0+1 tradeable entry), `macro-th-surprise-*` (gross edge < 0.7% TH
cost), `ts-supplier-long` (beta not alpha, placebo edge +0.2%).

## How to verify

```bash
cd experiments/incident-matcher
python3 run_backtest.py --placebo 5   # regenerates data/backtest_results.json + playbooks.yml
python3 entry_timing.py               # entry-lag sensitivity
```

US prices: `python3 fetch_us_prices.py` (98/102 tickers; FSR/NKLA/UDC/
VZIO are known delistings). TH prices read-only from
`$INCIDENT_MATCHER_TH_DATA` (default the gold-thb-usd-causality data
dir on tony-dell). Card comms posted with full summary.

lessons:
- Walk-forward PROVED gates kill in-sample winners: ts-peer-long was
  "significant" in OPS-2490's CAR study yet lost −1.26%/trade once
  entry moved to a tradeable t0+1 — CAR-window t-stats do not transfer
  to entry-timing-constrained P&L.
- Placebo edge reframes "winners": ts-supplier-long made +1.9%/trade
  but only +0.2% vs random-date placebo — window beta, not event alpha.
  Always report real-vs-placebo, not just real.
- TH basket round-trip cost (~0.7%) exceeds most event edges: both
  directions of macro-th-surprise lost net — check cost vs gross edge
  before building any TH pattern.
- `data/` is gitignored everywhere in this repo — price panels and
  backtest outputs must regenerate on-host; commit only code + small
  generated YAML (playbooks.yml).
- Same-day catalog events must be excluded from each other's analog
  set AND from pattern stats (exit_date < event_date rule) — without
  it the walk-forward leaks.
