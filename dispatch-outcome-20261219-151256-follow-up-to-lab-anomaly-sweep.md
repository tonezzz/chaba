# dispatch-outcome — lab-anomaly-survivor-validation (2026-12-19)

## What was done
Ran the OPS-1743-style gauntlet on all 6 lab-anomaly-sweep survivors
(H1a, H1b/H2, H3, H4, H9, H10) with gates pre-registered BEFORE scoring
(`research/anomaly_survivor_validation.yml`, committed `ab98b98`).
Gauntlet script `experiments/fdi-sector-impact/research/
anomaly_survivor_gauntlet.py` reuses anomaly_sweep loaders +
microstructure_factor_study share-count sim + lowvol_implementability
masking verbatim; full PIT universe (set_pit_stocks, ~290 names incl
delisted, TR-adjusted).

## Verdicts
| survivor | verdict |
|---|---|
| H2 52w-high momentum | **PROMOTE-TO-PAPER** — all gates pass; paper card OPS-2688 (`lab-set-52w-high-paper`) filed |
| H1b 21d momentum | MONITOR — fails 50M floor, dies at 1.5% RT, era decay |
| H3 turn-of-month | MONITOR — real (+0.50%/4d SET, +0.61% SET50) but underperforms SET50 buy-and-hold standalone; overlay-only value |
| H10 XAU January | MONITOR — weakened to +1.49%/mo on 1991+ splice (n~34 Jan); pre-2011 diff NEGATIVE — era-concentrated, not law |
| H1a 5d reversal | **KILL** — signal real (98% survives beta-adj) but sim −371pp; turnover ~31-66%/yr vs ~19%/yr gross |
| H4 day-of-week | **KILL** — standalone dies on costs; overlay wrong-signed (−0.73%/yr; post-month-end Mondays earn +16bp) |
| H9 SPX→SET | **KILL** as strategy — intraday conditioning improves vs always-intraday but SET's edge is overnight premium; absolute-negative at all costs |

## Deliverables
- `docs/reports/anomaly-survivor-validation-2026-12-19.md` — scorecard +
  gold-book note (XAU Jan ≈ +฿110-120k on 51BG at recent-era magnitude —
  watch-note for January, not a position change)
- `research/anomaly_survivor_validation.yml` — pre-registration (commit ab98b98)
- `experiments/fdi-sector-impact/research/anomaly_survivor_gauntlet.py` — gauntlet engine
- `experiments/fdi-sector-impact/data/anomaly_survivor_gauntlet.json` — machine output (gitignored lab data)
- `docs/ssot/idea-register.yml` — 2 new entries (set-5d-reversal verdict-dead,
  set-52w-high-momentum ledger), findings appended to seasonal /
  set-index-calendar-timing / bovespa-overlay, experiment_counts updated
- Card `lab-set-52w-high-paper` (OPS-2688) created via board-api for the
  promoted survivor

## Verify
```
/tmp/fdi-venv/bin/python experiments/fdi-sector-impact/research/anomaly_survivor_gauntlet.py
# -> experiments/fdi-sector-impact/data/anomaly_survivor_gauntlet.json
```

## Commits
- `ab98b981df8` pre-registration (before scoring)
- `fe2dd0d0f95` gauntlet script + report + register

## lessons:
- Long-history calendar anomalies can halve: XAU January +3.8%/mo on 2011+ dropped to +1.49%/mo on the 1991+ splice with a NEGATIVE pre-2011 diff — always re-test survivors on the longest available series before promoting.
- Anomaly "survival" at sort level does not imply harvestability: H1a kept 98% of its spread after beta-neutralization yet the portfolio sim lost −371pp — turnover × retail cost is the killer, so sort-level p-values alone are not evidence.
- Conditioned overlays can be wrong-signed: the unconditional Monday −13.6bp does NOT apply to month-end entry days (+16bp there — TOM dominates); always re-measure the effect ON the days the strategy actually trades.
- SET's return is structurally an overnight premium (cc +13.8% vs open→close −210.6% over 12.7y) — any US-session lead-lag signal can only harvest the intraday slice, which is negative drift.
- mfs.all_metrics needs end="2100-01-01" (not None) and masked_topk needs a DataFrame — copied signatures from microstructure_factor_study/lowvol_implementability save a debug cycle.
