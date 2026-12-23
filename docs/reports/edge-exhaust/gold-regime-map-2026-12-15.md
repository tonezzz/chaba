# Gold edge regime map — edge-exhaustion (2026-12-15)

Where/when does the `experiments/gold-thb-usd-causality` paper-trade rule make money? Full-history replay of `live/paper_trade.py run()` (2015-06-01 → 2026-12-14, `cost_rt=0.0012` = measured YLG round-trip) with `live/mtf.py` features joined, daily P&L bucketed by **lagged** `mtf_score` (known at prior close — no look-ahead). Reproduce: `experiments/gold-thb-usd-causality/regime_map.py` → companion `gold-regime-map-2026-12-15.json` (card `edge-exhaust-gold-regime-map`, OPS-2541).

## Accounting fix — the earlier "-0.2 THB/day" was wrong

Daily P&L is measured as the change in **economic wealth** = cumulative realized CONVERT pnl + open-position mark. The naive `diff(mtm_thb)` used in the first in-session pass is distorted: while FLAT the ledger carries the *last* realized pnl as `mtm_thb`, so every BUY books a spurious `-last_pnl` reset (~16 buys × thousands of THB). Corrected baseline:

- strategy wealth +28,219 THB total = **+9.38 THB/day** (was reported as -0.2)
- buy-and-hold 1 bar (`xau_thb_bg` diff) = **+13.42 THB/day** (~+40.4k THB, +213%)
- strategy in-position 89.7% of days; 16 buys / 15 round-trips

The same artifact **fabricated the per-TF "inversion"** in the first pass (weekly bear +14.5 vs bull -15.7). On wealth accounting the per-TF states are monotone, not inverted (see JSON `by_mtf_*`). Treat the first-pass per-TF table as void.

## Regime map — lagged mtf_score buckets

| lagged score | n days | strat THB/d | buy-hold THB/d | **excess THB/d** | gold %/d | in-pos % |
|---|---|---|---|---|---|---|
| <=-2 | 152 | +17.21 | +19.75 | **-2.54** | +0.106 | 91.4 |
| (-2,0] | 361 | +2.69 | +1.48 | **+1.21** | +0.009 | 97.8 |
| (0,2] | 310 | -0.04 | -0.70 | **+0.66** | -0.002 | 96.5 |
| >2 | 2186 | +11.27 | +16.95 | **-5.67** | +0.050 | 87.3 |

**The headline "edge" does not survive the benchmark.** At score <=-2 the strategy made +17.2 THB/day — but buy-and-hold made +19.8. Inside the 7 episodes (2015-12-02→2018-11-01, 152d total) strategy and bench P&L are *identical* day-for-day: the rule was simply long through gold's post-bear mean-reversion. Timing value-add there ≈ 0 (excess -2.5/d ≈ flat-days + costs). The excess-vs-bh is **positive only in the middle regimes** ((-2,0] and (0,2]) and **negative at both extremes** — the opposite of a "condition on the extreme" story.

Regime persistence: `mtf_score <= 2` last occurred **2019-06-21**; the >2 bucket has been continuous for ~7.5 years (2,186 of 3,010 days). The <=-2 "edge" is a 2015–2018 historical artifact — 7 episodes, effective n≈7, non-recurring so far.

## Deeper conditioning

- **thb_state (vs med20):** when THB below median the strategy makes +38.6/d but bh +51.2 (excess -12.7); when above, -17.1 vs -18.7 (excess +1.6). The rule's *relative* value-add lives in THB-rich regimes — consistent with its design (sell gold→USD when baht weak, re-buy when strong).
- **r5_xau quintile × score:** strat THB/d is monotone in the r5 quintile inside every score bucket; the lowest quintile (deepest 5d losers — where the buy rule fires) is negative across all score buckets. Buying 5-day dips keeps catching falling knives short-term.
- **vol5 regimes** (coverage only from 2020-07-09, n=1,672 — entirely inside the >2 regime, so it cannot discriminate the low-score edge): excess negative in all terciles (low -8.4, mid -1.2, high -10.7 THB/d).
- **DXY 50d regime:** weak conditioner; >2-bucket excess -10.2 THB/d when DXY below its 50dma vs -1.9 when above.
- **Position mix (the mechanism):** in the >2 regime the 277 FLAT days averaged **+70.5 THB/day** of forgone bench gain and the 14 USD_LEG days **+258.7 THB/day**. The sell rule (r5>3% spike + thb above median) exits after strength, and re-entry requires r5<=0 + thb below — so the strategy is systematically out-of-position on the biggest up-days. That is the -5.7 THB/day excess: adverse selection, not regime alpha.

## Variant grid — inverted-MTF and sell-side conditioning

In-sample, wealth totals (full table in JSON `variant_grid`; `eval_mtf.py` carries the same inverted variants for the standard harness window):

| variant | RT | realized THB | open mtm | total wealth | THB/d | final pos |
|---|---|---|---|---|---|---|
| base | 15 | +28,924 | -704 | +28,219 | +9.38 | LONG |
| gate3 (buy iff ms>=3) | 15 | +25,446 | -704 | +24,742 | +8.22 | LONG |
| sellmax0/−1/−3 (≈never sell) | 1 | +128 | +40,494 | +40,622 | +13.50 | LONG |
| sellmax5 | 6 | +36,855 | -704 | +36,151 | +12.01 | LONG |
| sm3-mh730 (sell iff ms<=3, 730d cap) | 6 | +35,597 | +7,880 | **+43,477** | +14.45 | LONG |
| inv-buy<=-2/-1/0/1/2/3 | 1–2 | -745…+5,921 | 0 | ≤+5,921 | ≤+1.97 | **FLAT** |

- **Inverted buy gates are refuted.** Conditioning buys on low/negative score produces 1–2 round-trips and ends FLAT — it sits out the entire 2019→2026 bull. Not tradeable.
- Requiring *high* score to buy (`gate0/1.5/3`) is monotonically *worse* than base — the overlay's buy-side sign is not the problem either; the base buy conditions (r5<=0, thb below) already do the work.
- **The only direction with positive evidence is restricting sells when score is high** (`mtf_sell_max`): sellmax≤3 degenerates to buy-and-hold (~+40.6k ≈ bh +40.4k); `sm3-mh730` reaches +43.5k on just 6 RTs — but those RTs are mostly multi-year max-hold exits (+43%/+23%/+66%), i.e. it is buy-and-hold with rare resets. The +3k edge over bh on 6 trades is thin evidence, not proven alpha.
- `eval_mtf.py` confirms the same pattern on its window (to 2026-10-31, no vol overlay): inv-g* end FLAT with ≤2 RTs; inv-sm* ≈ baseline.

## OOS cross-check — the 42d ledgers (2026-11-02 → 2026-12-14)

Every OOS ledger sits entirely in the >2 bucket — `mtf_score` is pinned at **+4.0** for the whole window (w=-1, m=0, q=+1, y=+1) while gold fell ~0.19%/day in THB terms:

| ledger | days | strat THB/d | bh THB/d | excess THB/d | in-pos % |
|---|---|---|---|---|---|
| ledger_oos (base) | 32 | -179.5 | -128.5 | **-51.0** | 54.8 |
| ledger_oos-hyst | 26 | -191.5 | -98.3 | **-93.2** | 52.0 |
| ledger_oos-mtf-verify | 30 | -157.2 | -101.4 | **-55.8** | 51.7 |
| ledger_oos-sm2t15mh730 | 32 | -144.8 | -128.5 | **-16.3** | 77.4 |
| ledger_oos-vol | 32 | -22.7 | -128.5 | **+105.8** | 12.9 |

The regime story matches OOS exactly: in the persistent >2 regime during a gold pullback, every variant that stays invested loses *more* than buy-and-hold (negative excess), and the bounded-sell variant (sm2t15mh730) loses less than base (-16 vs -51) — the same ordering as in-sample. The only positive-excess OOS variant is `oos-vol`, which the volume filter kept ~87% flat — supporting "the edge is in staying out during high-vol chop", not in MTF conditioning.

## Verdict

**The gold edge is a regime-conditional mean-reversion story at the *instrument* level — not a strategy edge, and not tradeable via the MTF overlay as speculated.** Gold itself rips after deeply-bearish MTF states (2015–2018 episodes), and a structurally ~90%-long strategy harvests that beta almost perfectly (strat≈bh inside the episodes). There is no positive timing alpha at the extremes: excess vs buy-and-hold is ≤0 in both extreme score buckets and only marginally positive in the middle ones. The dominant defect is the **sell side in persistent uptrends** — adverse selection costs ~-5.7 THB/day vs bh in the >2 regime, which is also where 100% of the OOS data lives. Inverted-MTF buy conditioning is refuted (misses the bull, ends FLAT); high-score buy gating is monotonically worse. If a tradeable follow-up exists it is sell-side: cap sells when `mtf_score` is high (`sell_max≤3`, trail, or max-hold bounds) — in-sample it matches or modestly beats buy-and-hold, OOS it reduced the bleed vs base — or the volume filter, the only OOS-positive overlay. The <=-2 regime has not recurred since 2019; do not architect around it.
