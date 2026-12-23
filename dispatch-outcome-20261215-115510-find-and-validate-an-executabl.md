# Dispatch outcome — god-mai-executable-proxy (2026-12-15)

## What was done

Rebuilt the gitignored SET data in-worktree (siamchart full-history zip →
mai/set/set50/tdex-set50/usd_thb, 2010→2026-12-14), assembled a
199-name current-mai-constituent universe (investing.com component names
→ TradingView tickers, 199/222 matched), and evaluated every executable
MAI proxy the card named plus the SET ETF complex. Re-ran the exact
dual-momentum rules proxy-natively and with MAI-index signals on each
proxy. Baseline reproduced exactly (+75.09%/Sharpe 0.626/bench −67.94%
via score_wave1.py on this vintage).

## Verdict: NO ADEQUATE PROXY

- **TDEX.BK** tracks SET50 TRI (corr 0.92 vs SET50), not MAI — MAI↔TDEX
  daily corr only 0.60, TE ~14%/yr; proxy-native dual-mom +13.2%/
  Sharpe 0.17. Wrong index, signal does not survive.
- **MAI futures: do not exist** — TFEX lists SET50 Index Futures only.
- **EW basket of 199 current mai members** is the best tracker
  (corr 0.812, TE 10.6%, beta 0.85) and retains the signal
  (+69.2%/Sharpe 0.53 proxy-native) — BUT median member turnover is
  0.52M THB/day (~$15k), only 35 names ≥2M THB/day, basket breadth grew
  56→198 names over the sample (current-membership lookahead; basket
  B&H +14~22% vs MAI −68%), and turnover-filtered "liquid" subsets lose
  both tracking (0.59–0.73) and the signal (Sharpe −0.19…+0.29).
- **BMSCG** (mid-small ETF) best ETF corr 0.69 but ~0.02M THB/day —
  dead fund. BSET100/1DIV wrong index. All SET ETFs fail.

Conclusion: the dual-mom edge lives in mai's illiquid long tail; no
tradeable instrument replicates it. mai-dual-momentum stays
incubate-paper — do not promote.

## Deliverables (committed on dispatch branch)

- `docs/reports/2026-12-15-mai-executable-proxy.md` — full report
- `docs/reports/trading-strategy-eval/mai-proxy-2026-12-15/` —
  proxy-scorecard.json (canonical), tracking stats, dual-mom scorecards,
  constituent ticker list + name-match audit
- `experiments/trading-strategy-eval/mai_proxy_eval.py` — reproducible
  eval (fetch + basket + tracking + dual-mom, uv/pandas)
- `experiments/trading-strategy-eval/strategy-registry.json` —
  `executable_proxy` evidence block on mai-dual-momentum
- `experiments/trading-strategy-eval/god_wiki_pages.py` + regenerated
  `.wiki` files; **published** Reports:Trading-Gods/Mai-Executable-Proxy
  (pageid 547) and MAI-Dual-Momentum (pageid 546, revid 1794)

## How to verify

```
uv run --no-project --with pandas --with numpy \
  python3 experiments/trading-strategy-eval/mai_proxy_eval.py \
  --data-dir experiments/gold-thb-usd-causality/data \
  --basket-dir <dir-of-ticker-CSVs> --out /tmp/psc.json
# baseline check: score_wave1.py on same data dir reproduces +75.09%/0.626
```

Note: per-ticker basket CSVs are regenerable via
`mai_proxy_eval.py --fetch-tickers <tickers.txt>` (~102MB siamchart zip,
~3 min); they were left in `.dispatch-scratch/mai-proxy/basket/`
uncommitted (bulk market data).

## Prior-attempt note

Attempts 1–4 all failed on provider rate-limit / ~10min wall, not task
logic. This run completed the full pipeline.

lessons:
- Siamchart `set-archive_EOD_1970-LAST.zip` (~102MB) contains EVERY SET
  security per day — one download yields index + ETF + full stock
  universe; parse once with a ticker wanted-set, ~3min total.
- set.or.th is fully Incapsula-walled (403 on /api/* and /static/*);
  investing.com index-components pages are scrapable and carry full
  name lists — fuzzy-match names to TradingView scanner descriptions
  (`scanner.tradingview.com/thailand/scan`) for tickers.
- Yahoo index feeds for SET indices are broken but TDEX.BK/THB=X chart
  API works; siamchart is the reliable SET source anyway.
- `usd_thb.csv` in gold-lab data/ is GIT-TRACKED — don't overwrite it
  with a partial refetch; restore with git checkout.
- TradingView scanner `type` field separates stock/dr/fund — filter
  `stock` before name matching to avoid DR collisions.
