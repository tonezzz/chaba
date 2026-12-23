# SET timing overlay — bovespa/msci_em/ftse composite on sector mom12 (2026-12-14)

Card `set-timing-overlay-variant-bovespa-msci-928c46`. Follow-on to
OPS-2426 (`global-indexes-2026-12-14.md`) and OPS-2427
(`global-markets-wave-2-2026-12-14.md`). Mark-only paper variant — no
live trading changes.

## What was wired

- **Script**: `experiments/gold-thb-usd-causality/live/set_timing_overlay_paper.py`
  — same `--tag` ledger pattern as `set_sector_paper.py` /
  `set_factor_paper.py`; writes `~/set-eval/paper/ledger_sector_<tag>_mom12_regime6m_global.csv`
  + `summary_sector_*.json`.
- **Job**: `set-timing-overlay-paper` in `ssot.jobs.yml` (tony_dell,
  monthly `*-*-02 07:50`, persistent) — chains
  `fetch_global_indexes_wave2.py --only bovespa,msci_em,ftse` (fetch is
  `;`-chained so a fetch failure never blocks the ledger) then runs the
  full-history tag and the forward-only `global-overlay-oos` tag
  (`--from 2026-12-14`, same pilot start as `sector-mom12-oos`).
  Rendered units committed under `systemd/generated/tony_dell/`.
- **Data**: predictor CSVs fetched via the wave-2 fetcher (Yahoo,
  append-only merge) and seeded to tony-dell's lab `data/` so the job
  has history from day one.

## Base choice (documented per spec)

Base = **sector mom12 regime6m** (`set_sector_paper.py --regime6m`),
not `set_paper_trade.py`. Reasons: (a) OPS-2426 H-B evaluated global
regimes directly on this exact strategy — the overlay question is the
natural continuation; (b) the monthly ledger cadence matches the
0.15% x |dw| cost convention — a daily-frequency overlay on a daily
binary-timing book (`set_paper_trade`, MAI dual-mom) would either be
cost-free signal-staring (dishonest) or cost-prohibitive (the
predictors' ~38-43bps next-day edge cannot survive 0.15%/side daily
in-out); (c) the reports nominate the survivors as
"risk-overlay/confirmation inputs", i.e. a filter on an existing gate,
which is exactly what regime6m already is.

## The one pre-registered rule

At each month-end rebalance date `d`:

```
comp_21d = mean over trailing 21 SET-calendar days ending at d of
            mean(daily return of bovespa, msci_em, ftse)
            (each ffilled <=5d onto the SET calendar — same alignment
             as research/global_markets_wave2.py)
invest   = regime_up AND comp_21d > 0
```

The composite is a **confirmation filter**: it can veto a month
(flat), it can never resurrect a regime-down month. All three wave-2
Phase-D joint survivors are in the composite (bovespa t=3.02,
msci_em t=4.19, ftse t=3.1 — dropping ftse would be an arbitrary
choice; `--series` allows a restricted rerun but that is a sensitivity
check, not a search). NaN composite (no predictor coverage) does not
veto. No parameters were searched.

## Results — in-sample 2007-01 → 2026-12 (239 monthly marks)

| book | total ret | CAGR | Sharpe(mo ann.) | maxDD |
|---|---|---|---|---|
| **overlay** (regime6m + comp>0) | +206.9% | 5.81% | 0.53 | -35.6% |
| **base** (regime6m only) | +358.3% | 7.97% | 0.55 | -44.1% |
| SET buy-hold | +119.6% | 4.04% | 0.30 | -55.7% |
| EW-all-PIT members | +55.5% | 2.25% | 0.21 | -63.0% |

Overlay vetoed 98/239 months (41%); of those, 54 were months the base
would have been invested. **The vetoed months averaged +0.93%/month
for the book** (sum +50pp of foregone monthly return) — the composite
being negative did NOT coincide with bad months for the sector book at
the monthly horizon. Cost 0.15% x |dw| applied identically to both
books (base stats reproduce the known-good sector ledger exactly:
+358.3% / Sharpe 0.55).

Yearly overlay-vs-base (%, earn-year): overlay won 2018 (-6.7 vs
-18.4), 2023 (-1.7 vs -9.3), 2025 (-8.1 vs -14.7) — risk-off years —
but gave back far more in recovery years (2009 +53 vs +65, 2010 +22 vs
+61, 2012 +34 vs +52, 2021 -2.6 vs +12.5, 2026 +30 vs +39).

## Verdict — honest

**No in-sample edge vs base.** The overlay reduced cumulative return
by ~151pp and improved max drawdown by ~8pp at slightly lower Sharpe
(0.53 vs 0.55). The daily next-day predictive edge documented in
OPS-2426/2427 does **not** transfer to a monthly confirmation gate
in-sample — at monthly aggregation the composite's sign is roughly a
coin-flip against the book's own momentum (vetoed months were net
positive). This is consistent with the reports' own framing: the
survivors are overlay-grade inputs whose daily edge is too small and
too fast for the strategy's horizon; whether a *risk-reduction* (not
return) benefit is real is exactly what the forward OOS ledger now
tracks. Per the card constraint the ledger ships anyway — the
`global-overlay-oos` tag starts marking forward from the 2026-12-14
pilot date (first eligible month-end ≈ 2026-12-31, earned January;
the `no rows` state until then is expected, same as `sector-mom12-oos`).

If OOS also shows no benefit, the honest retirement path is to let the
monthly job keep marking (cheap) and close the card on evidence — the
daily-frequency question (does the composite help as a *daily* de-risk
overlay net of realistic costs) is a different, likely negative-EV
variant not worth a ledger.

## Reproduce / verify

```
cd experiments/gold-thb-usd-causality
python3 live/fetch_global_indexes_wave2.py --only bovespa,msci_em,ftse
.venv/bin/python live/set_timing_overlay_paper.py --from 2007-01-01 \
    --tag global-overlay --out /tmp/setov
.venv/bin/python live/set_timing_overlay_paper.py --from 2026-12-14 \
    --tag global-overlay-oos --out /tmp/setov
```

Ledger + summary on tony-dell: `~/set-eval/paper/ledger_sector_global-overlay{,-oos}_mom12_regime6m_global.csv`
+ `summary_sector_*.json` (seeded 2026-12-14 with the in-sample run
above; regenerated monthly by the `set-timing-overlay-paper` timer).
