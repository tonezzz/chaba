# VI Data Sources Recon — 2026-12-25

Targets: (a) vi-set-pit-fundamentals (OPS-3299), (b) vi-thai-cashflow-fix (OPS-3300), (c) vi-bank-scorecard (KNB-3302), (d) vi-eval regen data (for vi-cost-model-realistic acceptance).

## (a) SET factsheet/XLS (for vi-set-pit-fundamentals, vi-thai-cashflow-fix)

SET50/SET100 factsheet XLS files exist at `/home/tony/CascadeProjects/dispatch-wt-20261222-145427-remainder-of-mddb-embed-throug/.dispatch-scratch/setconst/files/` (56 files, e.g. `SET50_100_H1_2005.xls`, `SET50_100_H2_2012.xls`). `experiments/gold-thb-usd-causality/data/set_constituents_pit.csv` references `source_file` values of the same names. They are not in a canonical checkout location; no filing-date keying established.

## (b) vi-thai-cashflow-fix

Needs SET factsheet data for FCF (BS/IS diffs). The XLS set above is the candidate source; the bank MDA panel (below) covers only BBL/KBANK (NPL/coverage), not FCF.

## (c) vi-bank-scorecard

Bank MDA panel CSV exists at `/home/tony/web-srv/docs/reports/bank-mda-panel-2026-12-19.csv`: tickers **BBL (20 rows)**, **KBANK (20 rows)** with `npl_ratio`, `coverage_ratio`, stage ratios. SCB/KTB absent.

## (d) vi-eval regen data

Blocked in this checkout: needs `data/vi-eval/panel-th.json`, `data/vi-backtest/timeseries`, `data/vi-backtest/bars` (per `ansible/playbooks/vi-eval-run.yml`). None present; the vi-eval actuator targets a job host.
