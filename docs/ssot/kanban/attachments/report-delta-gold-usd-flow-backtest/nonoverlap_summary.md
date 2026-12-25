# Non-overlapping 21d forward-return test (phase 0)

|asset|signal|n true|false|mean true|false|diff|t|
|---|---|---:|---:|---:|---:|---:|---:|
|DELTA|usd_pressure|39|75|-0.6%|7.8%|-8.3%|-2.02|
|DELTA|gold_rotation|31|83|7.3%|4.0%|+3.2%|+0.62|
|SET|usd_pressure|38|76|-2.0%|1.0%|-3.0%|-3.24|
|SET|gold_rotation|34|80|-0.5%|0.3%|-0.8%|-0.75|

These reduce overlap dependence versus the overlapping daily table; they are lower-power but cleaner.
