# MAI Executable Proxy — evaluation (2026-12-15)

Card: `god-mai-executable-proxy` · Script: `experiments/trading-strategy-eval/mai_proxy_eval.py`
Data window: 2015-06-02 → 2026-12-14 · Cost model: 0.15%/side, close fills (exact_rules)

**Verdict: NO ADEQUATE PROXY.** MAI Dual-Momentum stays `incubate-paper`
(signal-quality evidence only). The edge lives in the illiquid mai long
tail; no tradeable instrument replicates it.

## Candidates tested

| Candidate | Corr vs MAI (daily) | TE ann. | Dual-mom proxy-native | Dual-mom MAI-sig→proxy | Liquidity |
|---|---|---|---|---|---|
| MAI index (untradeable baseline) | — | — | **+75.09% / Sharpe 0.626 / DD −20.9%** (bench −67.94%) | — | n/a |
| EW basket, 199 current mai members | **0.812** | 10.6% | +69.2% / 0.53 / DD −33.4% | +128.0% / 0.87 | med 0.52M THB/day/name; only 35 names ≥2M |
| EW basket ≥1M THB/day (60 names) | 0.642 | 20.3% | +33.0% / 0.26 | +152.1% / 0.73 | still thin |
| EW basket ≥2M THB/day (35 names) | 0.587 | 24.9% | +69.6% / 0.29 | +92.2% / 0.59 | ~2M THB/day floor |
| EW basket ≥5M THB/day (17 names) | 0.727 | 16.7% | −29.7% / −0.19 | +39.1% / 0.32 | signal lost |
| Turnover-weighted all (199) | 0.756 | 11.0% | +6.9% / 0.13 | +37.0% / 0.55 | — |
| Turnover-weighted ≥2M (35) | 0.704 | 12.3% | −11.8% / −0.14 | +24.1% / 0.37 | — |
| **TDEX.BK** (SET50 TRI ETF) | 0.598 | 14.4% | +13.2% / 0.17 | −7.1% / −0.07 | med ~3.9M THB/day |
| **BSET100** (SET100 ETF) | 0.590 | 15.4% | −12.1% / −0.12 | −1.8% / 0.01 | med 0.86M THB/day |
| **BMSCG** (mid-small CG ETF) | 0.693 | 14.0% | +45.3% / 0.56 (from 2019-01) | +37.4% / 0.61 | med **0.02M THB/day — dead** |
| **1DIV** (SET high-div ETF) | 0.478 | 17.1% | +34.6% / 0.33 | +11.0% / 0.17 | med 0.40M THB/day |
| MAI futures | — | — | — | — | **do not exist** (TFEX: SET50 futures only) |

Baseline reproduced exactly on this data vintage: score_wave1.py gives
+75.09% / Sharpe 0.626 / bench −67.94% — matches the registry headline.

## Findings

1. **TDEX does not track MAI — it tracks SET50.** Correlation TDEX↔SET50
   is 0.92 (its mandate is SET50 TRI). MAI↔TDEX daily corr is only 0.60;
   MAI and SET50 themselves correlate just 0.62. MAI has been roughly
   flat-to-down since 2010 (−4%) while SET50 gained +91% — different
   return streams. Proxy-native dual-mom on TDEX: +13.2%/Sharpe 0.17 —
   the signal does not survive.

2. **No MAI futures exist.** TFEX lists SET50 Index Futures (S50) only;
   no mai-linked derivative was found.

3. **The only decent MAI tracker is a ~200-stock equal-weight basket.**
   Built from 199 current mai constituents (investing.com component
   names fuzzy-matched to TradingView SET tickers — 199/222 matched,
   artifacts in `mai-proxy-2026-12-15/`). Corr 0.81, TE ~10.6%, and
   proxy-native dual-mom retains +69.2%/Sharpe 0.53 — the timing signal
   genuinely transfers. **But:**
   - *Survivorship/lookahead*: the basket is today's member list. In
     2015 only ~56 of the 199 names traded; breadth grew to ~198 by
     2024. Basket B&H +14~22% vs MAI −68% — dead mai names are absent,
     inflating every basket return. Only 14 names have complete
     2015+ history.
   - *Liquidity*: median member turnover 0.52M THB/day (~$15k). Just
     35 names ≥2M THB/day, 17 ≥5M. A 199-name basket of sub-$100k/day
     stocks is not executable at meaningful size — and the turnover-
     filtered subsets that WOULD be tradeable lose both tracking
     (corr 0.59–0.73) and the signal (Sharpe −0.19…+0.29).

4. **SET ETFs are all wrong-index or dead.** BMSCG (mid-small-cap) has
   the best ETF correlation (0.69) but trades ~0.02M THB/day median —
   untradeable, and only since 2018. TDEX is the most liquid SET ETF
   (~3.9M THB/day median) yet still thin and SET50-linked.

5. **Signal-from-index / execute-on-proxy** (MAI signals are
   observable daily even though MAI isn't tradable) inflates further
   (+128%/0.87 on ew_all) — but inherits the same basket survivorship,
   so it is not honest evidence of tradeability.

## Interpretation

The dual-momentum edge is concentrated in the illiquid, higher-beta
long tail of the mai market — precisely the segment no ETF, future, or
practical basket can hold. This is the same p-it family lesson as
neglect-liquidity and stock-mom6: signal-quality evidence that cannot
survive honest execution assumptions.

## Recommendation

- Keep `mai-dual-momentum` at `incubate-paper`; do not promote.
- Registry updated (`executable_proxy` block), wiki pages regenerated
  (`Reports:Trading-Gods/Mai-Executable-Proxy` verdict = NO ADEQUATE
  PROXY).
- Only remaining path: a point-in-time mai membership universe
  (graduation/delisting calendar) + capacity-constrained basket —
  expected uneconomic at 0.5M THB/day median member turnover; card only
  if Tony wants the PIT-ma universe built for other reasons.

## Reproduce

```bash
# fetch constituent prices (needs /tmp/mai_tickers.txt — committed copy:
# docs/reports/trading-strategy-eval/mai-proxy-2026-12-15/mai_constituent_tickers.txt)
python3 experiments/trading-strategy-eval/mai_proxy_eval.py \
  --data-dir experiments/gold-thb-usd-causality/data \
  --basket-dir <dir-with-per-ticker-CSVs> \
  --fetch-tickers docs/reports/trading-strategy-eval/mai-proxy-2026-12-15/mai_constituent_tickers.txt
# NOTE: --fetch-tickers fetches then exits; run eval without it after.
uv run --no-project --with pandas --with numpy \
  python3 experiments/trading-strategy-eval/mai_proxy_eval.py \
  --data-dir experiments/gold-thb-usd-causality/data \
  --basket-dir <dir> --out proxy-scorecard.json
```

Data provenance: siamchart.com `set-archive_EOD_1970-LAST.zip` +
`set-archive_EOD.zip` (per-day all-security EOD, verified vs set.or.th
quotes per fetch_funds.py docstring); MAI/SET/SET50/TDEX/BMSCG/BSET100/
1DIV + 199 member tickers, 2010-01→2026-12-14. usd_thb.csv = repo
canonical (FRED+Yahoo merge). Constituent names: investing.com
`indices/mai-components` (222 names, snapshot 2026-12-15); name→ticker
map: `mai-proxy-2026-12-15/mai_constituent_name_map.json` (fuzzy
≥0.72, 199 matched / 23 unmatched).

## Artifacts

- `docs/reports/trading-strategy-eval/mai-proxy-2026-12-15/proxy-scorecard.json` — full machine-readable scorecard
- `…/proxy_stats_baskets.json` — tracking stats per basket variant
- `…/proxy_dualmom_scorecards.json` — earlier scratch-run scorecards (mixed-signal variant)
- `…/mai_constituent_tickers.txt`, `…/mai_constituent_name_map.json` — universe + match audit
- `experiments/trading-strategy-eval/mai_proxy_eval.py` — reproducible eval
