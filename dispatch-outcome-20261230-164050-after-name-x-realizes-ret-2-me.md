# Dispatch outcome — sector-sympathy-lag-peer-drift-after-sin-1ac82f

Card: `sector-sympathy-lag-peer-drift-after-sin-1ac82f` (OPS-3661), dispatched on mn01.

## What was done

Ran the peer-drift study Tony approved via board request `sympathy-gate-decision`
(answer: run-study, 2026-12-30 04:25). New script
`experiments/gold-thb-usd-causality/research/sector_sympathy_peer_drift.py`
(system python3 + numpy only, ~20s on the shared data tier).

Design: 41,705 |ret|>2% events on the 29-name jump-score universe
(2000-01 → 2026-12). Peers = same-sector members of `set_pit_sectors.csv`
with `set_pit_stocks_tr` total-return panels (188 panels loaded,
delisted names included). Equal-weight peer basket forward returns at
h=1,2,3,5 trading days from close of event day, aggregated to
sector-day observations (29,299 event / 38,080 baseline sector-days —
multiple same-sector same-day events collapse to one obs). Event name
and same-day-event peers excluded from baskets. Baseline = sector-days
with zero scored-name jumps.

## Result — NULL for lagged propagation (the hypothesized mechanism)

Pooled vs unconditional baseline it looks like sympathy: up-jump peers
+81.5bp at h5 (t=11.0), +29.8bp excess vs baseline; down-jump peers
underperform baseline by -24.3bp h5; yearly-stable (23-27/27 yrs
positive — much better than OPS-3660's own-name 14/24).

But three mechanism checks show it is NOT lead-lag/sympathy propagation:

1. **Co-move split** — peer drift is +39.5bp h5 (t=8.3) only when the
   peer basket already moved ≥+0.5% with the shock on day d. Peers that
   had NOT moved show +15.3bp h5 (t=1.4, flat across horizons) — no
   reliable lagged catch-up.
2. **Momentum-matched baseline** — non-event sector-days whose peer
   basket already moved ≥+0.5% in the shock direction produce identical
   forward returns: up-event excess vs matched = **-0.2bp at h5**
   (dn = -9.7bp). The jump event adds nothing beyond contemporaneous
   sector co-movement + ordinary sector momentum.
3. **Episode collapse** (>5 trading-day gap per symbol) drops pooled
   significance to t≈1.5 — the effect rides on clustered sector-shock
   days.

Verdict: post-jump peer drift exists vs an unconditional baseline but
is fully explained by co-movement/momentum — no tradeable sympathy-lag
edge. Negative result; card's hypothesis tested and rejected.

Side correction to the earlier feasibility audit: FIN/TRANS scored
names are singletons, but their sectors have 20/15 peers in the map —
events on AEONTS/RCL do have peer baskets (prior "no peers" note was
scored-universe-only).

## Deliverables

- `experiments/gold-thb-usd-causality/research/sector_sympathy_peer_drift.py`
- `docs/reports/2026-12-30-sector-sympathy-peer-drift.json` (full grid)
- `docs/reports/2026-12-30-sector-sympathy-peer-drift.md` (tables)
- `docs/ssot/jobs/experiments/2026-12-30-sector-sympathy-peer-drift.yml`
  (decision trail)

## Verification

```
cd experiments/gold-thb-usd-causality
python3 research/sector_sympathy_peer_drift.py \
  --data "$DATA_DIR/gold-thb-usd-causality/data" \
  --out-json ../../docs/reports/2026-12-30-sector-sympathy-peer-drift.json \
  --out-md ../../docs/reports/2026-12-30-sector-sympathy-peer-drift.md
```

Key numbers: `by_horizon.*.up.excess_vs_matched_bp` ≈ 0 at h=5;
`comove_split.groups.flat_opp` t<1.5; `episodes_robustness` t≈1.0-1.6.

spec_coverage:
  - item: "After name X realizes |ret|>2%, measure forward returns of same-sector peers (SET sector map in tier) over h=1,2,3,5 days vs non-event baseline"
    status: done
    note: 41,705 events, 188 peer panels, sector-day obs h=1,2,3,5 vs 38k baseline sector-days — docs/reports/2026-12-30-sector-sympathy-peer-drift.{json,md}
  - item: "Gate: run only if impulse-response study shows post-jump drift rather than reversion"
    status: done
    note: gate resolved upstream — OPS-3660 ambiguous, tony answered run-study 2026-12-30 04:25; study executed and answered (drift vs baseline exists but is momentum-explained, not lagged sympathy)
  - item: "tests whether shocks propagate cross-sectionally (lead-lag/sympathy mechanism)"
    status: done
    note: mechanism test negative — matched-baseline excess ~0bp, flat_opp peers t=1.4, episode t~1.5; verdict NULL documented in jobs yml

lessons:
  - Event-study "sympathy/drift" needs a momentum-matched baseline (condition on the peer basket's own event-day move) — unconditional-baseline excess here was 100% sector co-movement + momentum (+30bp pooled -> ~0bp matched).
  - set_jump_risk_scores.csv + set_pit_sectors.csv + set_pit_stocks_tr ARE in the shared tier on mn01 now (older satellite-gap note is stale for this host).
  - Sector-day aggregation is mandatory with 41.7k clustered events — event-level t overstates significance ~4x.
  - sym_ret (sign-aligned) misleads when the baseline itself drifts (SET peer baskets +52bp/5d) — report raw-vs-baseline excess per sign.
