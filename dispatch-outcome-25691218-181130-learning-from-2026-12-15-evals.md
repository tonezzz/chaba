# Dispatch outcome — flat-regime-allocation-what-should-the-b-8ba588

Card: `flat-regime-allocation-what-should-the-b-8ba588` (OPS-2623)
Branch: `dispatch/25691218-181130-learning-from-2026-12-15-evals`

## What was done

Evaluated 8 candidate defensive sleeves for the 102/239 months (42.7%)
when the regime6m gate holds the sector-mom12 paper book flat, on the
live ledger `~/set-eval/paper/ledger_sector_sector-mom12_mom12_regime6m.csv`
(2007-01→2026-12, monthly marks, 0.15%×|Δw| cost incl. flat-leg
boundary crossings). Baseline equity rebuild verified to 3e-05.

New artifacts (commit `565f6c0217a`):

- `docs/reports/set-flat-regime-defensive-2026-12-18.md` — report
- `docs/reports/set-flat-regime-defensive-2026-12-18/set-flat-regime-defensive.json`
  — machine-readable stats (sleeve flat-month stats, composites,
  restricted window)
- `docs/reports/set-flat-regime-defensive-2026-12-18/flat-regime-sleeve-returns.csv`
  — per-month sleeve returns for all 239 rows
- `docs/reports/set-flat-regime-defensive-2026-12-18/inputs/` —
  harvested BoT policy-rate (205 rows 2005→2026), BoT T-bill monthly
  yields, 1DIV.BK daily total-return index
- `experiments/gold-thb-usd-causality/research/set_flat_regime_defensive.py`
  — eval script (reproduces all numbers)

Also landed (auto-committed in `e0a7f6dd869` compaction commit):
`--flat-sleeve {none,gold_usd,gold_thb,sethd,mai,usd_carry}` flag in
`live/set_sector_paper.py` — writes a separate `*_flat-<sleeve>`
ledger, verified against the eval composites to <0.05% relative.

## Result

**Gold wins decisively; everything else is noise or worse.**

| composite | total | CAGR | Sharpe | maxDD | Calmar |
|---|---|---|---|---|---|
| gated + cash0 (live) | +358% | 7.97% | 0.55 | −44.1% | 0.18 |
| gated + policy cash | +416% | 8.62% | 0.59 | −41.3% | 0.21 |
| gated + gold THB | +1010% | 12.89% | 0.73 | −26.6% | 0.48 |
| gated + gold USD | +1243% | 13.97% | 0.76 | −30.1% | 0.46 |
| gated + SETHD / 1DIV / carry / MAI | +105–538% | — | ≤0.57 | worse DD | ≤0.20 |

Recommendation in report: gold (THB terms preferred for a THB book) as
the flat-regime sleeve is a candidate overlay; also take the free
policy-rate cash upgrade (+0.6pp/yr). Caveat flagged: the gold edge is
concentrated in the post-2019 bull (flat-month ann ~5.3%/Sharpe 0.37
in 2007–2018 vs ~19–24%/Sharpe 1.5–1.7 in 2019–2026) — return
substitute, not capital preservation.

## How to verify

```bash
cd experiments/gold-thb-usd-causality
.venv/bin/python research/set_flat_regime_defensive.py \
  --data ~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/data \
  --ledger ~/set-eval/paper/ledger_sector_sector-mom12_mom12_regime6m.csv \
  --extdata ../../docs/reports/set-flat-regime-defensive-2026-12-18/inputs \
  --restrict-from 2011-09-30 \
  --out /tmp/flatreg-check   # diff JSON vs committed artifact
```

Card comms posted with the outcome. No push (dispatch mode).

lessons:
- The devin CLI harness auto-commits worktree state as "Compaction summary" commits at session boundaries — check `git show HEAD:<file>` before assuming edits are uncommitted.
- Worktree copies of `live/` scripts need `--data ~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/data` since lab CSVs are gitignored and absent from worktrees.
- BoT BOTWEBSTAT.aspx scraping works for Thai policy rate + T-bill yields (FRED lacks them): GET reportID → parse __VIEWSTATE/__EVENTVALIDATION → POST drpFromMonth/Year (`xxxx01xx`/`yyyyxxxx`) + btnSubmit; reportID 223 has the 2005→2025 archive, 1011 only ~recent months.
- `usd_thb_extended.csv` has bad ticks pre-2003 (e.g. 1997-07-02 +23%) — fine for post-2007 windows, check before earlier use.
- Composite evals should fall back to cash on missing sleeve marks (coverage-fair) — naive zero-fill silently penalizes late-starting series like SETHD/1DIV.
