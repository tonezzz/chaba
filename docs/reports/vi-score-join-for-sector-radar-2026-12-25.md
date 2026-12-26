# VI Score Join for Sector Radar — Feasibility — 2026-12-25

Card OPS-3317: "Assess feasibility: do fresh vi-scores exist for radar candidate names (screen universe + book names)? If coverage adequate, add score field to radar picks and secondary sort; else document gap and what scoring run would be needed."

## Candidate universe (union)

| Source | Names | Count |
|---|---|---|
| Radar v1 screen universe (`set50_stock_screen.json`) | 56 TH tickers | 56 |
| VI book names (vi-paper ledger `positions`) | AEONTS.BK, BBL.BK, RCL.BK, SIRI.BK, SPALI.BK, TOP.BK | 6 |
| PIT book names outside the screen (from radar-v2 card brief) | TOA, MEGA, ICHI, AP, TTB, PRM, BLA, ITC, CHG, PR9 (OSP/AMATA/HMPRO/ADVANC already in screen) | 10 |

Union: **72 distinct candidates**.

## Coverage

Fresh vi-scores: `data/vi-score/fundamentals` (140 records; TH names carry the `.BK` suffix, e.g. `BBL.BK.json`; US names plain).

- Covered: **44 / 72 (61%)**
- Missing: **28 rows / 24 distinct names**

Missing (24 distinct): AEONTS, AP, AWC, BJC, BLA, BTS, CHG, COM7, EGCO, ICHI, ITC, LH, MEGA, PR9, PRM, RATCH, RCL, SIRI, SPALI, TLI, TOA, TU, VGI, WIN.

## Verdict

Coverage is **not adequate** (44/72 = 61%). Per the card, the gap is documented here; the join (score field added to radar picks + secondary sort) is blocked until a vi-score ingest run produces records for the 24 missing TH names. Those symbols are TH tickers present in the SET universe (set_constituents_pit.csv / set50 screen) but absent from `data/vi-score/fundamentals`.

Sources: `/home/tony/CascadeProjects/chaba-data/gold-thb-usd-causuality/data/set50_stock_screen.json` (screen, 56), `/home/tony/CascadeProjects/chaba/docs/reports/vi-paper-ledger.json` (book), card `radar-v2-extend-sector-radar-beyond-56-n-15033c`, `data/vi-score/fundamentals`.
