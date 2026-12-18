# MAI Dual-Momentum + SMA200 Entry Gate — scorecard

Card: `edge-exhaust-mai-dual-mom-px-sma200-entr-afaf99` · strategy `mai-dual-momentum-sma200-entry` · parent variant of `mai-dual-momentum` · registered 2026-12-19 · generated 2026-12-18T21:50:45+00:00

Variant of the canonical MAI dual-momentum rule with an added entry gate `px >= SMA200`. Registered as a SEPARATE candidate — the live rule has no entry SMA gate and is unchanged (`set_paper_trade.py --entry-sma-gate` is opt-in, default off).

## Evidence

- window: 2015-06-02 → 2026-12-17 (11.54y)
- total return: **97.32%** vs benchmark -68.13% (excess 165.45pp)
- CAGR 6.07% · Sharpe 0.76 · maxDD -15.2% · exposure 22.51%
- trades: 5 BUY / 5 round-trips · win 40.0% · mean RT 19.16%
- cost 0.15% per side · fill: close signal; new position earns next close-to-close return
- final pos: FLAT

## Sensitivities

| variant | window | return | Sharpe | maxDD | RT |
|---|---|---|---|---|---|
| trailing-10y | 2016-12-19 → 2026-12-17 | 71.49% | 0.73 | -14.76% | 3 |
| canonical-rule-same-window (mai-dual-momentum, no entry gate) | 2015-06-02 → 2026-12-17 | 75.09% | 0.63 | -20.9% | 54 |

## Verdict

**incubate** — total return +97.3% vs benchmark -68.1% over the tested window; Sharpe 0.76 under the baseline daily close-to-close engine; only 5 round-trips — far less statistically meaningful than the canonical rule's 54; would fail deflated-Sharpe at any plausible trial count; entry gate selected on the same window it is scored on (post-hoc variant) — forward OOS ledger tag oos-sma200entry is the deciding evidence

Verification: **insample-only** — post-hoc gate selection on the scored window; the `oos-sma200entry` forward ledger (set-paper-trade job, from 2026-12-19) is the arbiter.

Machine-readable: `scorecard.json` · ledger: `ledger_mai-dual-momentum-sma200-entry.csv`

Reproduce (needs gitignored lab data — copy `mai.csv` + `usd_thb.csv` from the tony-dell exec checkout `~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/data/`):

```bash
python3 experiments/trading-strategy-eval/score_mai_sma200_entry.py \
    --data experiments/gold-thb-usd-causality/data \
    --out docs/reports/trading-strategy-eval
```
