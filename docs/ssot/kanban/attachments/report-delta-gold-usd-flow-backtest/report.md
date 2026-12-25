# DELTA macro-rotation exploratory backtest

Data through 2026-12-24; Yahoo daily bars; decision at close, next-period returns; long-only cost 0.15% per transition.

## Conditional forward 21d returns

|asset|regime|mean when true|mean when false|diff|t approx|n true|
|---|---:|---:|---:|---:|---:|---:|
|DELTA|usd_pressure|0.6%|7.3%|-6.7%|-7.47|850|
|DELTA|gold_rotation|5.2%|4.8%|0.3%|0.30|645|
|HANA|usd_pressure|-1.7%|3.1%|-4.8%|-7.84|850|
|HANA|gold_rotation|0.7%|1.7%|-1.0%|-1.52|645|
|KCE|usd_pressure|-0.1%|2.3%|-2.4%|-3.75|850|
|KCE|gold_rotation|0.2%|1.9%|-1.8%|-2.61|645|
|AOT|usd_pressure|0.1%|1.0%|-1.0%|-2.86|850|
|AOT|gold_rotation|0.2%|0.9%|-0.7%|-1.46|645|
|KBANK|usd_pressure|0.6%|1.1%|-0.5%|-1.45|850|
|KBANK|gold_rotation|0.1%|1.2%|-1.2%|-2.81|645|
|SET|usd_pressure|-1.0%|0.6%|-1.7%|-7.71|849|
|SET|gold_rotation|-0.5%|0.2%|-0.7%|-2.73|646|

## Trading backtests — key diagnostics

|asset|strategy|total|CAGR|Sharpe|maxDD|turnovers|exposure|
|---|---|---:|---:|---:|---:|---:|---:|
|DELTA|buy_hold|2282.0%|38.2%|0.85|-67.1%|1|100%|
|DELTA|avoid_usd_pressure|874.6%|26.1%|0.72|-66.4%|168|64%|
|DELTA|avoid_gold_rotation|358.5%|16.8%|0.56|-83.7%|237|73%|
|DELTA|avoid_either_regime|241.0%|13.3%|0.52|-68.6%|288|44%|
|DELTA|diag_only_usd_pressure|48.2%|4.1%|0.29|-60.4%|167|36%|
|DELTA|diag_only_gold_rotation|155.8%|10.1%|0.47|-64.7%|236|27%|
|HANA|buy_hold|47.3%|4.0%|0.33|-82.6%|1|100%|
|HANA|avoid_usd_pressure|82.1%|6.3%|0.36|-62.9%|168|64%|
|HANA|avoid_gold_rotation|-17.1%|-1.9%|0.16|-79.9%|237|73%|
|HANA|avoid_either_regime|-24.9%|-2.9%|0.06|-62.0%|288|44%|
|HANA|diag_only_usd_pressure|-51.1%|-7.0%|-0.12|-69.3%|167|36%|
|HANA|diag_only_gold_rotation|-12.7%|-1.4%|0.08|-53.0%|236|27%|
|KCE|buy_hold|29.8%|2.7%|0.30|-82.0%|1|100%|
|KCE|avoid_usd_pressure|27.8%|2.5%|0.26|-65.3%|168|64%|
|KCE|avoid_gold_rotation|25.5%|2.3%|0.26|-75.3%|237|73%|
|KCE|avoid_either_regime|-3.8%|-0.4%|0.13|-57.5%|288|44%|
|KCE|diag_only_usd_pressure|-38.6%|-4.8%|-0.03|-65.1%|167|36%|
|KCE|diag_only_gold_rotation|-49.1%|-6.7%|-0.12|-71.6%|236|27%|
|AOT|buy_hold|58.3%|4.8%|0.31|-65.1%|1|100%|
|AOT|avoid_usd_pressure|-13.8%|-1.5%|0.05|-69.3%|168|64%|
|AOT|avoid_gold_rotation|43.3%|3.7%|0.28|-49.4%|237|73%|
|AOT|avoid_either_regime|-10.8%|-1.2%|0.02|-48.0%|288|44%|
|AOT|diag_only_usd_pressure|11.2%|1.1%|0.15|-30.9%|167|36%|
|AOT|diag_only_gold_rotation|-45.6%|-6.0%|-0.30|-65.8%|236|27%|
|KBANK|buy_hold|95.7%|7.1%|0.40|-68.1%|1|100%|
|KBANK|avoid_usd_pressure|-10.1%|-1.1%|0.06|-67.5%|168|64%|
|KBANK|avoid_gold_rotation|54.7%|4.6%|0.31|-46.1%|237|73%|
|KBANK|avoid_either_regime|-13.6%|-1.5%|0.01|-50.5%|288|44%|
|KBANK|diag_only_usd_pressure|31.9%|2.9%|0.26|-39.3%|167|36%|
|KBANK|diag_only_gold_rotation|-37.7%|-4.7%|-0.28|-62.3%|236|27%|
|SET|buy_hold|-8.8%|-0.9%|0.01|-44.3%|1|100%|
|SET|avoid_usd_pressure|-22.7%|-2.6%|-0.17|-39.4%|170|64%|
|SET|avoid_gold_rotation|-13.5%|-1.5%|-0.06|-42.3%|239|73%|
|SET|avoid_either_regime|-23.0%|-2.6%|-0.27|-33.7%|294|44%|
|SET|diag_only_usd_pressure|-28.9%|-3.4%|-0.33|-37.3%|169|36%|
|SET|diag_only_gold_rotation|-48.4%|-6.5%|-0.72|-51.4%|238|27%|

## Foreign-flow monthly test

|asset|lag|mean next month after positive flow|after negative flow|diff|t approx|corr|n|
|---|---:|---:|---:|---:|---:|---:|---:|
|DELTA|1|3.1%|5.5%|-2.4%|-0.65|-0.07|118|
|DELTA|2|2.3%|5.9%|-3.6%|-0.93|-0.18|118|
|HANA|1|2.5%|0.8%|1.6%|0.54|0.03|118|
|HANA|2|-1.5%|2.7%|-4.2%|-1.40|-0.18|118|
|KCE|1|1.4%|1.3%|0.2%|0.06|0.03|118|
|KCE|2|-2.2%|3.0%|-5.3%|-1.76|-0.23|118|
|AOT|1|1.3%|0.4%|0.9%|0.65|0.03|118|
|AOT|2|1.5%|0.3%|1.1%|0.85|0.14|118|
|KBANK|1|0.8%|0.9%|-0.0%|-0.03|-0.01|118|
|KBANK|2|0.6%|1.0%|-0.3%|-0.25|0.07|118|
|SET|1|0.2%|-0.0%|0.2%|0.22|0.00|118|
|SET|2|-0.2%|0.2%|-0.4%|-0.53|-0.02|118|