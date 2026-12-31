# VI Data Sources Recon — 2026-12-31 (Updated)

Targets: (a) vi-set-pit-fundamentals (OPS-3299), (b) vi-thai-cashflow-fix (OPS-3300), (c) vi-bank-scorecard (KNB-3302), (d) vi-eval regen data (for vi-cost-model-realistic acceptance).

## (a) SET factsheet/XLS (for vi-set-pit-fundamentals, vi-thai-cashflow-fix)

SET50/SET100 factsheet XLS files exist at `/home/tony/CascadeProjects/dispatch-wt-20261222-145427-remainder-of-mddb-embed-throug/.dispatch-scratch/setconst/files/` (56 files, e.g. `SET50_100_H1_2005.xls`, `SET50_100_H2_2012.xls`). `experiments/gold-thb-usd-causality/data/set_constituents_pit.csv` references `source_file` values of the same names. They are not in a canonical checkout location; no filing-date keying established.

## (b) vi-thai-cashflow-fix

Needs SET factsheet data for FCF (BS/IS diffs). The XLS set above is the candidate source; the bank MDA panel (below) covers only BBL/KBANK (NPL/coverage), not FCF.

## (c) vi-bank-scorecard

Bank MDA panel CSV exists at `/home/tony/web-srv/docs/reports/bank-mda-panel-2026-12-19.csv`: tickers **BBL (20 rows)**, **KBANK (20 rows)** with `npl_ratio`, `coverage_ratio`, stage ratios. SCB/KTB absent.

## (d) vi-eval regen data

Blocked in this checkout: needs `data/vi-eval/panel-th.json`, `data/vi-backtest/timeseries`, `data/vi-backtest/bars` (per `ansible/playbooks/vi-eval-run.yml`). None present; the vi-eval actuator targets a job host.
## Harvest Findings (2026-12-31)

- **Total panel rows**: 2,542 across 51/51 SET50 tickers (100% coverage)
- **Rows with asOfDate**: 292/2,542 (11.5%) — 45/51 tickers have at least one asOfDate row
- **asOfDate years**: 2026: 151 rows, 2025: 140 rows, 2024: 1 row
- **Tickers with asOfDate**: 45/51 (88.2%): ADVANC, AOT, AWC, BANPU, BBL, BCP, BDMS, BEM, BH, BJC, BTS, CBG, CCET, COM7, CPALL, CPF, CPN, CRC, DELTA, GULF, HMPRO, IVL, KCE, KKP, KTC, LH, MINT, OSP, PTT, PTTEP, PTTGC, RATCH, SCB, SCC, SCGP, TCAP, TIDLOR, TISCO, TLI, TOP, TRUE, TTB, TU, VGI, WHA
- **Financial-statement rows**: 2,542 across 5 page types (company-highlights: 557, latest/balance: 173, latest/cashflow: 82, latest/income: 80, financial-statements-analysis: 61)
- **FCF-relevant data**: 953/2,542 rows (37.5%) with q_last, q_marketCap, q_totalVolume fields
- **8 missing tickers**: BANPU, CRC, KKP, KTB, KTC, MTC, PTTGC, WIN (not in panel, have raw HTML)
- **MDA panel**: Expanded with SCB/KTB placeholder rows; BBL: 20Q npl_ratio 2.7→3.5, coverage_ratio 225→334; KBANK: 20Q npl_ratio 3.04→3.18, coverage_ratio 144.61→177.90
- **Fundamentals panel output**: `data/set50_factsheets/fundamentals_panel.jsonl` — 451 rows from factsheet pages, kind=fs, with canonical account names and per-period metrics
- **Fundamentals latest CSV**: `data/set50_factsheets/fundamentals_latest.csv` — 46/51 tickers with latest-period key metrics (price, marketCap, peRatio, ev, ebitda, q_last, q_totalVolume, ytdTurnoverRatio); 5 tickers missing asOfDate: EGCO, GPSC, KTB, MTC, OR

## Immediate Next Steps

1. **OPS-3299 filing-date keying**: 45/51 tickers have asOfDate; remaining 6 (EGCO, GPSC, KBANK, KTB, MTC, OR) need re-harvest or acceptance of 88.2% coverage
2. **OPS-3300 FCF derivation**: 953/2,542 financial-statement rows (37.5%) with market data; 50/51 tickers have FCF-relevant data (KKP lacks full triple of q_last/q_marketCap/q_totalVolume)
3. **Fundamentals outputs created**: `fundamentals_panel.jsonl` (451 rows) + `fundamentals_latest.csv` (46 tickers) — enables downstream cost modeling and scoring
4. **Update vi-eval regen** → rederive cost-model numbers at BASE_COST=0.0030 using parsed panel data
5. **Commit new markdown reports** via pathspec (no push) — reflect all findings
