# chirp-market-pilot (OPS-2735)

Voyager-style matched-filter pilot on daily market data. See card
`chirp-matched-filter-pilot-detect-schedu-057ed7` and lesson
`Education:Chirping Spread-Spectrum Signal Detection And Market Analogues`.

## Run

```bash
experiments/gold-thb-usd-causality/.venv/bin/python \
    experiments/chirp-market-pilot/pilot.py
```

Reads `experiments/gold-thb-usd-causality/data/{set,set50,xau_usd,usd_thb}.csv`,
writes `out/pilot_results.json`.

## What it tests

- **A — synthetic validation:** a +40 bps "chirp" every 7th day in
  ~123 bps/day noise. Per-event SNR −8.4 dB (invisible singly); the
  matched filter at the true period hits t=10.7 and the period scan
  ranks p=7 first — machinery works.
- **B — calendar matched filters:** day-of-week and turn-of-month on
  SET and SET50 daily returns.
- **C — epoch folding** (pulsar-search analogue): fold returns into
  phase bins for periods 2–120 d, score vs circular-shift null.
- **D — cross-asset lead-lag:** XAU/USD and USD/THB vs SET, lags −5..+5,
  empirical p from 1000 circular shifts.

## Headline results (2026-12-19)

- SET day-of-week is *not* flat: Mon −16 bps (t=−4.0), Thu +12.9 bps
  (t=+4.3), Wed +9.2 bps (t=+2.8). SET50 similar sign pattern.
- Turn-of-month: last & first trading day ≈ +15–25 bps, t≈2–2.7.
- No periodicity 2–120 d survives the fold null (best p≈0.08).
- USD/THB↔SET same-day corr −0.19 (p≈0, but contemporaneous/mechanical —
  THB beta, not a tradeable lead). XAU/USD shows a weak 1-day lead on
  SET (corr 0.068, p≈0) worth a follow-up with proper controls.

Caveats: daily close-to-close bars, raw t-stats (autocorrelation and
multiple comparisons inflate them), no costs. Treat as hypothesis
generation, not alpha.
