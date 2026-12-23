# VI verdict report — 2026-12-14

2 logged verdict(s) across 2 symbol(s); 2 open watch verdict(s). Advisory only — nothing here feeds vi-score.py or vi-paper.py.

Method: verdict anchored at first daily bar on/after `verdict_date` (fallback assessment `date`); returns are adjclose (total return, dividends+splits adjusted) from the vi-backtest bar cache — same convention as vi-backtest.py / vi-flags-backtest.py. Forward horizons mature at +3/+6/+12 calendar months; `ret→date` is verdict-to-latest-bar. Peer earnings = quarterly net income YoY / TTM-vs-prior-TTM from the Yahoo fundamentals-timeseries endpoint (cache data/vi-verdicts/earnings/, ~100d).


## Verdict vs forward returns

| file | sym | verdict | verdict date | days | px@verdict | ret→date | +3m | +6m | +12m |
|---|---|---|---|---|---|---|---|---|---|
| TOA.BK-2026-12-13.md | TOA.BK | watch | 2026-12-13 | 0 | 15.60 (2026-12-14) | +0.0% | — | — | — |
| SYNTEC.BK-2026-12-13.md | SYNTEC.BK | watch | 2026-12-14 | 0 | 1.74 (2026-12-14) | +0.0% | — | — | — |

## By verdict — return to date

| verdict | n | mean days | mean ret→date | median ret→date |
|---|---|---|---|---|
| watch | 2 | 0 | +0.0% | +0.0% |

## Open watch verdicts — trigger check

Latest verdict per symbol is `watch`. Advisory surface only: flags say a named trigger MAY have fired — the human re-reads the verdict; nothing auto-acts.

### SYNTEC.BK — watch (2026-12-14)

- Change-my-mind: I'd buy if related businesses are blooming so we can expect them to follow — i.e. property/construction/hotel end-markets turning up first (order book leads earnings). Also need: 2 more quarters of steady profits + receivables stabilizing (wc_drift flag). Reject if real-money size needs larger caps. (Tony verdict 2026-12-14 — agreed with Devin suggestion, refined the trigger to a sector read-across.)
- trigger: peer earnings: 4/7 improving

| peer | score | gate | sector | NI YoY | TTM YoY | improving |
|---|---|---|---|---|---|---|
| AMATA.BK | 87.5 | True | Real Estate | +12.1% (2026-09-30) | — | yes |
| CPN.BK | 85.7 | True | Real Estate | -9.1% (2026-09-30) | — | no |
| QH.BK | 72.4 | True | Real Estate | -30.9% (2026-09-30) | — | no |
| SIRI.BK | — | None | — | +32.1% (2026-09-30) | — | yes |
| WHA.BK | 67.3 | False | Real Estate | +19.1% (2026-09-30) | — | yes |
| STECON.BK | — | None | — | +137.0% (2026-09-30) | — | yes |
| CK.BK | 68.8 | True | Industrials | -25.7% (2026-09-30) | — | no |

### TOA.BK — watch (2026-12-13)

- Change-my-mind: a pullback toward ~13-14 THB, OR two more quarters of earnings growth proving the rally is deserved. (Tony verdict 2026-12-13, agreed with Devin suggestion.)
- trigger: price<=14: not yet (last 15.60)


## Caveats
- Verdict dates are human-entered (`verdict_date:`); the t=0 bar is the first trading day on/after it, so 'days' and returns start at the next session, not the click.
- ret→date mixes horizons — compare only rows with similar `days`; the +3m/+6m/+12m columns are the clean forward reads once matured.
- 'watch' verdicts are open-ended; a later assessment file for the same sym supersedes (latest verdict_date wins the watch list).
- Peer 'improving' = latest-4-quarter NI sum above prior-4 (YoY fallback); quarterly types are sparse for some names — 'no data' is absence of cache/fetch, not flat earnings.
- Local-currency returns; no transaction costs; Yahoo restates history (same caveats as vi-backtest).

