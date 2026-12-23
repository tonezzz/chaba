# Dispatch outcome — signal-geom-intraday (OPS-2579)

## What was done

Built `experiments/trading-strategy-eval/intraday_structure.py` and
ran it over the `set_intraday` archive (read directly from the live
lab checkout `~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/data`,
same convention as the causality-screen dispatch) plus gold legs
(GC=F, USDTHB → goldTHB product).

Three tests per card spec:

1. **Per-hour seasonality** — bar open→close returns by ICT hour for
   an equal-weight top-20-liquid SET proxy (turnover-ranked from the
   1h bars themselves), the 5 indexes, pooled 101-stock
   cross-section, and gold legs. clustered_edge day-collapsed t-stats.
2. **Vol signature** — log-log slope of per-period stdev vs sampling
   interval, non-overlapping returns inside continuous runs (5m→4h
   on the ~1mo 5m window; 15m check on ~2mo). Applied per stock,
   per index, and to gc_f / thb_x / goldTHB.
3. **Overnight gap vs intraday drift** — SET-calendar day split
   (open 10:00 ICT bar / prev close 16:00 ICT bar) for every stock
   and index, extending the 2026-12-14 index-level study; goldTHB
   SET-session-aligned (03:00/09:00 UTC bars ≈ 10:00/17:00 ICT) plus
   gc_f and thb_x on UTC days.

## Findings (full detail in the report)

- **SET first hour is reliably negative**: h10 mean −4.0…−6.5bp,
  clustered t −2…−3 across all SET-family indexes AND pooled stocks
  (only 14% of stocks positive at h10); h11 rebounds +2.3…+2.9bp
  (t≈+2.5); h14 afternoon-reopen is second positive cell. Vol is
  U-shaped. Statistically real, ~8–11bp gross spread vs ~30bp RT —
  sub-cost standalone, useful as conditioning/filter. MAI breaks
  the pattern.
- **Gold shows no directional hour seasonality** (±4bp noise);
  only vol clustering by session.
- **Vol signature validates the method**: GC=F slope 0.507 (r²≈1)
  textbook-diffusive; stocks 0.35–0.37 sub-diffusive (microstructure
  + 42% median flat-bar staleness); indexes 0.55–0.60
  super-diffusive (clustering, no microstructure). goldTHB 0.53,
  USDTHB 0.42.
- **ON/ID anomaly extends to stocks**: 82% of stocks on>oc; median
  on +10.3bp/d vs oc −6.9bp/d; market-agg on +10.4 t=3.3 / oc −8.5
  t=−2.1; intraday drift decayed H1→H2 (−15.9→−1.1bp/d) while
  overnight persisted.
- **goldTHB does NOT share the SET anomaly**: on +7.3bp/d t=1.2
  n.s., decayed to ~0 in H2. USDTHB alone has the stronger ON
  signature (on +2.6bp/d t=5.4) — THB-weakness-overnight.

## Deliverables

- `experiments/trading-strategy-eval/intraday_structure.py`
- `docs/reports/edge-exhaust/intraday-structure-2026-12-15.md`
- `docs/reports/edge-exhaust/intraday-structure-2026-12-15.json`
- `docs/reports/edge-exhaust/intraday-structure-2026-12-15-hours.csv`
- `docs/ssot/jobs/experiments/2026-12-15-intraday-structure.yml`

## Verify

```bash
python3 experiments/trading-strategy-eval/intraday_structure.py \
  --data ~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/data \
  --out docs/reports/edge-exhaust
```

Re-run reproduces the JSON/CSV/MD numbers (script prints the output
paths; ~8s runtime).

## Notes

- Card has no `pipeline: ci` field — card-pipeline not run.
- Data is gitignored lab data read from the live checkout (not
  copied into the worktree); script takes `--data` so it runs
  anywhere the archive is mounted.

lessons:
- set_intraday 1h bars are ICT period-start labels at hours 10–16 plus rare 16:30 auction prints — filter minute==0 for hour-of-day stats or the 16:30 print contaminates hour 16.
- ~42% of stock hourly bars are exactly flat (stale carried prices, worst at lunch h13 ~63%) — always report zero_frac / ex0 variants; zeros also mechanically push vol-signature slopes below 0.5.
- File naming: index series are `<name>_bk_<interval>.csv` (set_bk, set50_bk...) while stock tickers already end in `_bk` — glob `*_1h.csv` then strip suffix carefully (name minus `_1h.csv` keeps `_bk`).
- goldTHB = GC=F × thb_x(USDTHB) inner-joined on hourly ts; SET-session-aligned day split uses 03:00 UTC bar open (~10:00 ICT) and 09:00 UTC bar close (~17:00 ICT, ~20min past SET close).
