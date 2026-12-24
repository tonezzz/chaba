# WIN.BK (Wyncoast Industrial Park) — manipulation cycle study
**Date:** 2026-12-23 · **Card:** report-win-manipulation-study (KNB-3124) · **Requested by:** Tony
**Data:** Yahoo Finance daily bars, WIN.BK 2016-12→2026-12 (2,426 rows); SET tier-2 universe (868 symbols, ~3y each).

## 1. Verdict on WIN

Yes — WIN.BK is a textbook pump-and-dump. 0.64 THB (Dec 2016) → **2.22 THB intraday peak (Apr 2022)** → **0.26 THB today = −88% from peak, −59% from IPO-era price**. The signature is unambiguous:

| Phase | Window | Price | Volume signature |
|---|---|---|---|
| Base | 2019–mid 2021 | 0.33–0.70 | ~1–25M shares/day baseline |
| **Ignition/accumulation** | Jul–Aug 2021 | 0.63→0.80 | weekly vol 8–9× baseline, choppy ±10% days |
| **Markup** | Sep–Nov 2021 | 0.80→1.43 | climactic weeks 330–450M shares; six +15–30% days |
| **Distribution (blow-off churn)** | Dec 2021–Apr 2022 | 1.2→2.22 high | **1.5–9× free-float-scale volume for months** — 1.6B-share weeks; price stalls while volume stays extreme |
| Markdown | May–Jul 2022 | 2.1→1.3 | volume dries up |
| **Final pump** | Jul 8 2022 | spike 1.74 (+26%) | 221M shares — last exit liquidity |
| Collapse | 2022–2026 | →0.26 | near-zero volume, abandoned |

Secondary mini-pumps: 2023-04 (+30% day), 2024-01 (+22% day), 2024-07 — each faded within weeks.

## 2. Cycle anatomy — what the manipulator does

1. **Accumulate quietly** in a low-float, low-price stock (WIN paid ~0.3–0.7 THB for years on <10M shares/day).
2. **Ignite** with a volume surge + breakout; retail FOMO arrives.
3. **Markup** via repeated near-limit up days (data shows >15% daily moves — beyond the normal ±15% band context, consistent with thin order books).
4. **Distribute for months** at the top: price goes sideways-to-up while volume runs 10–100× normal — this is shares changing hands from insiders to retail. **This is the longest and most detectable phase.**
5. **Final vertical spike** (Jul 2022, +26% day) = last liquidity grab, then abandonment.

## 3. Signal backtest — can we detect it?

Event-study over all 868 SET tier-2 stocks (3y, ~29k signal events) + WIN full history:

| Signal | Definition | n | +20d mean/med | +60d mean/med | Verdict |
|---|---|---|---|---|---|
| **IGNITION** (buy) | close > 60d high AND vol ≥4× 20d-median | 5,224 | −0.1% / −1.6% | −1.2% / −3.9% | **No edge — loses money** |
| STEALTH (buy) | vol ≥8× with <7% move | 17,203 | ~0% | −1.2% / −1.4% | No edge |
| **DIST_CLIMAX** (exit) | vol ≥8× + weak close + >50% run-up | 1,536 | −2.1% / −4.9% | **−7.1% / −12.0%** | **Strong exit signal** |
| DIST_BREAK (exit) | close < 5d low after run-up | 860 | −0.7% / −2.8% | −4.2% / −8.2% | Moderate |
| DIST_FAIL (exit) | 20d-high fail day | 4,445 | −0.8% / −1.3% | −2.1% / −3.9% | Weak |

**Trade sim** (buy next open on IGNITION, sell on distribution signal / 40d timeout / −15% stop, 0.5% round-trip cost):
- Exit-on-climax: 2,607 trades, **34% win rate, −2.1%/trade**
- Exit-on-any-distribution: 2,799 trades, **34% win rate, −1.0%/trade**
- Conditioning on top-100 manipulated stocks does NOT rescue it (−0.8 to −2.5%/trade).

On WIN specifically: IGNITION first fired **2021-04-23 @0.53** — 3 months before the real markup — lucky timing, not skill; the same signal fired in 2017/2018/2023/2024 and lost every time. DIST_CLIMAX clustered **2022-03-22→30 @1.72–1.98**, correctly front-running the top (fwd 60d −14% to −31%).

## 4. Honest conclusions

1. **You cannot buy the start of a manipulation pump profitably.** Breakout+volume entries are systematically late — they ARE the distribution. Win rate ~34%, negative expectancy after costs.
2. **You CAN detect the end.** `DIST_CLIMAX` (extreme volume + weak close after >50% run-up) has −12% median forward 60d return — a reliable **exit/avoid** trigger for anyone holding these names.
3. **The profitable side is the short side** (−12% median after climax), but SET retail has no practical single-stock short for these names. Access would need offshore CFD/prime-broker arrangements — different risk/regulatory profile.
4. **Best retail use: a watchlist/avoid-list.** If you must speculate, the edge is being early BEFORE ignition (impossible to time) — so treat high-score names as "do not touch / sell into strength," not "buy the breakout."

## 5. Manipulated-stock catalog (SET tier-2, 3y window, score = f(run-up, vol spikes, ±15% days, vol))

Top of 868 screened (full table: `catalog_top40.csv`; caveats: includes illiquid microcaps, some preferreds filtered, Yahoo data on <0.10 THB names is noisy):

| Sym | Last (THB) | Max 120d gain | Max vol× | Vol-days >20× | Score |
|---|---|---|---|---|---|
| VIBE | 0.37 | +250% | 125,000× | 46 | 46.0 |
| ROCK | 10.45 | +84% | 123,000× | 57 | 44.1 |
| TSI | 0.04 | +133% | 5,700× | 72 | 42.8 |
| TRV | 1.82 | +102% | 76,000× | 38 | 42.5 |
| UMS | 0.58 | +412% | 29,500× | 33 | 42.4 |
| PG | 6.48 | +48% | 275,000× | 51 | 41.5 |
| NATION | 0.02 | +150% | 4,000× | 38 | 41.4 |
| NOVA | 4.80 | +105% | 34,000× | 61 | 40.1 |
| M-PAT | 1.45 | +171% | 18,700× | 36 | 40.0 |
| QDC | 0.06 | +1,640% | 358× | 38 | 39.9 |
| AIRA | 0.88 | +76% | 5,700× | 92 | 39.4 |
| KC | 0.01 | +200% | 555× | 58 | 39.0 |
| MUD | 0.57 | +169% | 3,580× | 57 | 38.7 |
| BROCK | 1.23 | +49% | 6,000× | 89 | 38.7 |
| TYCN | 1.62 | +20% | 37,000× | 93 | 37.9 |

WIN ranks ~37/868 on the 3y window (its main pump predates the window; on 10y data it's a top-5 manipulator).

## 6. Caveats

- Yahoo daily bars; SET corporate actions (stock dividends) may distort some microcap series; signals used `adjclose`.
- No intraday/odd-lot data; SET odd-lot market is where manipulation often shows first.
- Catalog score is a heuristic ranking, not a manipulation finding — high score ≠ proven manipulation.
- Costs assumed 0.5% round trip; actual SET retail ~0.25–0.5% + slippage on microcaps is worse (spreads of 1–3 ticks on 0.3-Baht stocks are huge %).

## 7. Artifacts

- `~/tmp-stock-analysis/` — `winbk_daily.csv`, `set_bars/` (868 CSVs), `stock_metrics.csv`, `manip_catalog.csv`, `signal_events.csv`, `trades.csv`, `catalog_top40.csv`, scripts `fetch_bars.py`, `analyze.py`, `signals.py`, `tradesim.py`.

## 8. Addendum — exhaustive long-side search (2026-12-23, follow-up ask)

Tested every plausible way to monetize the cycle long-side across the same 868-stock panel:

| Variant | n | Win% | Mean/trade (net) |
|---|---|---|---|
| Ignition → exit on climax | 2,607 | 34% | −2.1% |
| Ignition → scalp +15% target | 2,694 | 37% | −1.5% |
| Ignition → scalp +25% target | 2,636 | 35% | −1.8% |
| Ignition → tight −8% stop | 2,687 | 31% | −1.7% |
| **Post-climax stabilization long** (buy 15d after climax if vol normalized & above climax low) | 423 | **24%** | **−5.6%** |

Post-climax path stats: median −10% further drawdown within 20d, best bounce only +4.3% median — there is no dead-cat bounce to harvest; it's a falling knife.

**Bottom line: the ONLY robust, tradeable signal is the short/exit side.** `DIST_CLIMAX` (vol ≥8× 20d-median + close in bottom half of range + >50% above 120d low) marks distribution with −12% median forward-60d. Uses:
1. **Exit trigger** if holding a flagged name (sell into the climax, don't wait for breakdown).
2. **Avoid-list flag** — a stock that just fired DIST_CLIMAX should not be bought for ~60d.
3. Clustered climaxes (repeat within 10d) are slightly worse (−13% vs −11.5%) — confirms markdown phase.

Everything long-side — breakouts, scalps, dead-cat bounces — loses after costs. The manipulator's edge is structural: they choose when to ignite, and every entry signal fires after they've already positioned.

## 9. Addendum 2 — 10-year panel re-test (2026-12-24)

Refetched 10y daily bars for all 868 tier-2 names (1.76M rows, 106k signal events). **This changes the picture importantly:**

### The climax signal is regime-dependent

| Era | dist_climax fwd-60d mean | median | Read |
|---|---|---|---|
| 2020–2021 (SET pump/squeeze mania) | **+11 to +14%** | ~0% | Climaxes were mid-pump fuel — selling them lost the squeeze |
| 2022 | −3.1% | −13.7% | Turn |
| 2023–2026 (current) | **−8 to −15%** | **−14 to −18%** | Reliable distribution marker again |

Unconditional 10y stats: mean +4.3% but **trimmed mean −1.2%, median −4.2%** — the positive mean is entirely a squeeze tail (p75 = +14.7%). Per-stock: only 274/633 stocks have positive mean f60.

### What improves the signal

- **Maturity conditioning** — climax with runup >100% AND ≥2 prior climaxes in 60d ("late-stage pump"): 2023+ subset n=194 → **mean −14.3%, median −22.6%** (vs −8%/−14% unconditioned).
- Pump age (days since runup crossed +50%) does NOT discriminate — fresh and old pumps both fade post-2023.
- WIN validation: the TRUE top cluster (2022-03-22→30 @1.72–1.98, prior60=2–6, runup 0.85–1.10) qualifies as late-stage and preceded −14% to −31% fwd-60d. Caveat: WIN's 2021 markup climaxes ALSO met late-stage criteria and preceded +26–59% — the signal marks "distribution regime," not the exact top tick.

### Revised bottom line

1. **dist_climax is a regime-gated EXIT signal, not a top-timer.** In the current (post-2023) regime it works: exit on climax saves ~10–20%. In a squeeze mania (2020-21 style) it whipsaws — gate it on market regime (e.g., only when the broad SET isn't in a volume mania) or accept it as an avoid-flag rather than a hard sell.
2. **LATE_DIST_CLIMAX** (runup>100% + ≥2 prior climaxes/60d + volr≥8 + weak close) is the sharpened version: 2023+ median −22.6% fwd-60d.
3. Long side remains dead in every variant tested (7 strategies, all negative expectancy).
4. The practical product is a **daily scanner**: flag any tier-2 stock printing volr≥8 + weak close + extended runup → mark "distribution risk" on the board/watchlist. chaba already has `set-anomaly-scan` running daily — this signal slots in as a new anomaly rule (R4).
