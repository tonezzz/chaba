# Hermes bounded-class eval — full

- corpus: `evals/hermes-lane/corpus-2027-01-01.jsonl` (25 items)
- model: `gemini-3.5-flash-lite` · toolsets: none (`-t ""`) · mode: shadow
- pass: **24/25**

| class | n | pass | avg wall |
|---|---:|---:|---:|
| structured_extract | 1 | 1/1 | 12.8s |
| summary | 24 | 23/24 | 9.1s |

| card | class | prior | ok | latency | error |
|---|---|---|---|---:|---|
| auto-card-producer-rate-limiting-board-i-f6a539 | summary | kk_mac_local/done | PASS | 52.33s |  |
| cash-sources-verify | summary | kk_mac_local/done | PASS | 10.72s |  |
| economic-linkage-atlas-input-output-tabl-7828e1 | structured_extract | kk_mac_local/done | PASS | 12.05s |  |
| gh-radar | summary | kk_mac_local/done | PASS | 5.73s |  |
| god-session-intraday-h0 | summary | kk_mac_local/done | PASS | 8.02s |  |
| gold-limit-order-tranche-timing | summary | devin/done | PASS | 7.71s |  |
| gold-step-advisor-morning-brief | summary | kk_mac_local/done | PASS | 6.56s |  |
| jevnest-bounded-package-planner | summary | kk_mac_local/done | PASS | 5.65s |  |
| jevnest-kk-mac-capacity-loop | summary | kk_mac_local/done | PASS | 5.26s |  |
| kasset-timer-watchdog | summary | kk_mac_local/done | PASS | 7.05s |  |
| kk-mac-lane-live-probe | summary | kk_mac_local/done | PASS | 4.09s |  |
| kk-mac-live-jev-probe2 | summary | kk_mac_local/done | PASS | 2.83s |  |
| kk-mac-live-jev-probe3 | summary | devin/done | PASS | 3.08s |  |
| kk-mac-live-probe-idc03-20261030 | summary | kk_mac_local/done | PASS | 3.58s |  |
| kk-mac-supervised-probe-20261113 | summary | kk_mac_local/done | PASS | 7.03s |  |
| kk-mac-token-e2e-20261126 | summary | kk_mac_local/done | PASS | 3.07s |  |
| lab-database-catalog | summary | devin/done | PASS | 5.83s |  |
| omen-exec-checkout-holds-uncommitted-dev-8bd317 | summary | kk_mac_local/done | PASS | 3.93s |  |
| set-investor-flow-direction-dig-072c65 | summary | kk_mac_local/done | PASS | 5.66s |  |
| settrade-fills-blotter-e-report-doc-endp-925304 | summary | kk_mac_local/done | PASS | 4.08s |  |
| timer-alert-idc03-or-key-watch | summary | kk_mac_local/done | PASS | 5.63s |  |
| timer-alert-tony-omen-weekly-digest | summary | kk_mac_local/done | PASS | 7.78s |  |
| vi-quant-hybrid-stock-framework-phase-0-77135e | summary | kk_mac_local/done | PASS | 3.19s |  |
| vi-us-build-edgar-adapter-universe-secto-3c0d75 | summary | kk_mac_local/done | FAIL | 24.72s | exit=2:  |
| vi-us-extension-build-edgar-adapter-universe-sector-ov-9f3a1c | summary | kk_mac_local/done | PASS | 4.55s |  |

## Retry

# Hermes bounded-class eval — retry

- corpus: `/tmp/corpus-one.jsonl` (1 items)
- model: `gemini-3.5-flash-lite` · toolsets: none (`-t ""`) · mode: shadow
- pass: **1/1**

| class | n | pass | avg wall |
|---|---:|---:|---:|
| summary | 1 | 1/1 | 41.2s |

| card | class | prior | ok | latency | error |
|---|---|---|---|---:|---|
| vi-us-build-edgar-adapter-universe-secto-3c0d75 | summary | kk_mac_local/done | PASS | 40.41s |  |
