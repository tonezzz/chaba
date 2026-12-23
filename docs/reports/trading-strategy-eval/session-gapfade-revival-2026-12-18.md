# Session gap-fade revival — scorecard (gap-down-long + cheaper execution)

2026-12-18 · card `god-session-gap-fade-revival` (OPS-2644) · program
`trading-strategy-evaluation-program` · script
`experiments/trading-strategy-eval/session_gapfade_revival.py` ·
machine output `session-gapfade-revival-2026-12-18.json`.

**Revival pass on the eval1 watch item.** eval1
(`session-intraday-h0-eval1-2026-12-15.md`) found the stock lunch-gap
fade the only real gross effect on ~2y of 1h bars (+13.5bp liq /
+15.7bp all, day-t 7.5/9.9, IS/OOS stable) but REJECTED it at the 30bp
RT flat cost bar (breakeven ~14–16bp). This pass tests the two frozen
revival hypotheses from the card — **(A) gap-down-long** (the gap-down
side is long-only, no SET shorting needed) and **(B) cheaper execution
path** (passive limit entry + cost-grid rescore) — plus one magnitude
sharpening (`gapdn-deep`, gap ≤ −1%) and a 15m precise-window
sensitivity. Pre-registered BEFORE scoring in
`strategy-registry.json → strategies["session-intraday"].exact_rules.revival_2026_12_18`
(trials 1106 → 1119 = +13 scored variants).

## Data & method

Same archive and conventions as eval1: `set_intraday` 1h bars,
2024-12-16 → 2026-12-17, **50,102 symbol-days, 106 symbols** (one extra
day vs eval1 — collector still running). Tiers identical: `idx` (5
indexes), `liq` (top-20 by median daily turnover: ADVANC, AOT, BBL,
BDMS, BH, CPALL, CPF, DELTA, GULF, KBANK, KTB, MINT, PTT, PTTEP,
PTTGC, SCB, SCC, TOP, TRUE, TTB), `all` (~75 stocks ≥120d,
survivorship-flagged). Gap distribution calibration (frozen with the
rules): lunch_gap is bimodal — ~50% of symbol-days have gap == 0 (no
afternoon repricing), P(gap<0) ≈ 0.28, P(gap<−100bp) ≈ 0.02.

Costs: headline net at registry **30bp RT flat for every variant**
(conservative — ignores maker rebate on passive entries). Every variant
is additionally rescored on RT grid {5,10,15,20,25,30}bp — rescores,
not new variants (registry counter_rule). Limit variants: resting bid
at `pm_open×(1−lvl)`, active during the 14:00 1h bar only, fill iff
`low(14:00 bar) ≤ limit`, entry at limit, unfilled = no trade.

## Verdicts

| variant | tier | n | gross bp (day-t) | net@30bp | breakeven RT | verdict |
|---|---|---|---|---|---|---|
| gapdn-long | liq | 2,824 | **+16.7 (+5.1)** | −13.3 | ~16.7bp | real edge, still sub-cost |
| gapdn-long | all | 13,192 | **+18.5 (+6.9)** | −11.5 | ~18.5bp | real edge, still sub-cost |
| gapdn-long | idx | 1,341 | −2.4 (−0.4) | −32.4 | — | no edge (stock microstructure) |
| gapdn-deep | liq | 110 | +27.0 (+0.5) | −3.0 | ~27bp | too thin on executable tier |
| gapdn-deep | all | 934 | **+45.4 (+3.7)** | +15.4* | ~45bp | *per-trade only — see below |
| gapdn-deep | idx | 6 | — | — | — | unscorable |
| gapdn-long-lim10 | liq/all | 1,507/7,123 | **−2.9 / −11.3** | −32.8/−41.2 | negative | **falsified — adverse selection** |
| gapdn-long-lim25 | liq/all | 1,497/7,072 | +12.1 / +3.6 | −17.9/−26.4 | ~12/4bp | worse than market entry |
| gapdn-long-15m | liq | 281 (38d) | +3.4 (+0.9) | −26.5 | ~3bp | provisional, does not confirm |

\* `all`-tier gapdn-deep per-trade net is +15.4bp but the honest
day-level collapsed stat is **−2.0bp, t = −0.27** — the per-trade mean
is inflated by a few large single-name days; clustered stats are the
arbiter and they say no.

## Per-hypothesis detail

### A. gap-down-long — direction CONFIRMED, cost bar NOT cleared

Isolating `lunch_gap < 0 → long pm_open → day_close` strengthens the
eval1 signal exactly as the dir-split predicted (gap-down side was
+16.7bp vs +9.4bp gap-up):

- **liq**: +16.7bp/trade gross, day-mean +14.4bp **t = +5.1**,
  clustered edge +12.5bp **t = +7.1** (p ≈ 1e-12), IS/OOS +15.0/+13.7
  same sign, hit(gross) 0.46. Net −13.3bp @30bp; day-net positive only
  at RT ≤ 10bp (t = 3.3 @5bp, 1.5 @10bp, −0.2 @15bp).
- **all**: +18.5bp/trade, day-mean +20.4bp **t = +6.9**, clustered edge
  +19.3bp **t = +19.6**, IS/OOS +19.8/+20.9. Net −11.5bp @30bp;
  day-net +5.4bp t=1.8 @15bp RT, ~breakeven @20bp.
- **idx**: −2.4bp — the effect remains stock-level microstructure, not
  index-level. 2024 stub negative (−42.7bp `all` / −78.6bp liq per-trade
  net) — the effect is a 2025–26 phenomenon, consistent with eval1.

This is the cleanest executable form of the effect (long-only, no
short-sale eligibility needed) and it is **still ~2× below the registry
cost bar**. It survives only if a real ≤~15bp RT vehicle exists.

### B. cheaper execution path — passive limits FALSIFIED

The obvious cheaper path — rest a bid below the afternoon open, get
filled at limit — fails on adverse selection, measured directly:

- lim10 (−10bp): fill rate ~53%, but **gross goes negative**
  (−2.9bp liq / −11.3bp all). Filled-days *market-entry* gross is
  **−12.8/−21.2bp** vs +16.7/+18.4bp on all gap-down days — the limit
  fills precisely on the days the fade fails (price keeps falling
  through the bid). The +10bp entry improvement cannot compensate.
- lim25 (−25bp): same fill rate, gross +12.1bp liq / +3.6bp all —
  **worse than plain market entry** (+16.7/+18.5) despite +25bp better
  fills. Deeper discount selects even worse.

Conclusion: on 1h bars there is no passive-entry free lunch; the
cheaper-execution hypothesis needs a different vehicle (real spread/
fee schedule, block crosses, or maker rebates — none observable in
this feed).

### Magnitude sharpening — gapdn-deep: interesting but not a revival

`lunch_gap ≤ −1%` long: `all` tier +45.4bp/trade gross (day-t 3.7,
clustered edge t 5.0, IS/OOS same sign, both SET regimes positive,
2025→2026 improving +13.9→+20.7bp net/trade). **But:**

- liq tier has only **n = 110** trades (deep gaps are rare in
  top-liquid names) with day-t 0.5 — **no replication on the
  executable tier**.
- The effect concentrates in `all` — the survivorship-flagged,
  thinner names where *real* costs are worse than the flat 30bp
  assumption (eval1 caveat, still true). Per-trade net +15.4bp @30bp
  flat is likely optimistic there; day-level net t = −0.27 says the
  edge is not statistically there anyway.
- Signature matches a microstructure bounce, not harvestable alpha.

### 15m precise-window sensitivity — does not confirm

`gapdn-long-15m` on liq (first 15m bar ≥14:30 as true afternoon open,
38 trading days 2026-10-19 → 2026-12-17): n = 281, gross +3.4bp/trade,
day-gross +4.9bp t = 0.9. Far weaker than the 1h proxy window —
either a thin/regime-limited sample or the 14:00-bar-open proxy was
carrying pre-open prints that flattered the entry. Provisional; does
not rescue the case. idx tier on the same window: −3.6bp.

## Scorecard fields (per-trade gross/net bp, day-level t)

| variant | tier | n_trades | traded% | gross bp | net@30bp | day-t gross | day-t net | edge t | Sharpe(net) | maxDD |
|---|---|---|---|---|---|---|---|---|---|---|
| gapdn-long | liq | 2,824 | 29.5% | +16.7 | −13.3 | +5.1 | −5.5 | 7.1 | −4.0 | −52.7% |
| gapdn-long | all | 13,192 | 27.7% | +18.5 | −11.5 | +6.9 | −3.3 | 19.6 | −2.4 | −37.6% |
| gapdn-deep | liq | 110 | 1.2% | +27.0 | −3.0 | +0.5 | −0.9 | 0.5 | −0.7 | −20.1% |
| gapdn-deep | all | 934 | 2.0% | +45.4 | +15.4 | +3.7 | −0.3 | 5.0 | −0.2 | −29.9% |
| lim10 | liq | 1,507 | 15.8% | −2.9 | −32.8 | −0.3 | −8.7 | −0.7 | −6.2 | −73.9% |
| lim25 | liq | 1,497 | 15.7% | +12.1 | −17.9 | +3.9 | −4.5 | 4.8 | −3.2 | −50.6% |
| lim10 | all | 7,123 | 15.0% | −11.3 | −41.2 | −1.9 | −11.8 | −4.1 | −8.5 | −82.3% |
| lim25 | all | 7,072 | 14.8% | +3.6 | −26.4 | +3.0 | −6.9 | 4.8 | −5.0 | −63.9% |

(Full per-variant day series, IS/OOS, regime/year splits, cost grid and
fill diagnostics in the JSON.)

## Verdict & recommendation

**REJECT the revival slate — no candidate emerges; the watch item
stays a watch item, now better characterized.**

- The lunch-gap-fade effect is real and its executable form is now
  known: **gap-down-long only** (+16.7–18.5bp gross, day-t 5–7,
  clustered t 7–20, IS/OOS stable, long-only). It needs ≤~15–18bp RT
  to survive — still below any cost model we can defend on this feed.
- The cheaper-execution hypothesis is **falsified**: passive limit
  entries are adversely selected (fills cluster on failing fades);
  lim10 gross goes negative, lim25 underperforms market entry.
- gapdn-deep's lone net-positive cell lives in the high-real-cost,
  survivorship-flagged `all` tier with no liq replication — a
  microstructure signature, not a candidate.
- The God itself is unaffected: it still rests on CAND-1
  breadth-conditioned afternoon tilt (INCUBATE forward-paper); the
  ~2027-01-25 forward re-run remains the OOS arbiter.

**What would actually revive it** (for the next look, not now):
real SET spread/fee evidence showing ≤15bp RT is achievable
(maker rebates, block crosses, or a cheaper broker schedule), or
~6+ months more 15m/5m accumulation to test the precise-window and
forward persistence of the gap-down side. Any such test = fresh
registration.

Registry: `session-intraday` evaluation + decision updated — outcome
stays `reject` for the candidate slate; revival recorded as
characterization, not promotion. Wiki `Reports:Trading-Gods/Session-Intraday`
updated to match.

## Caveats

- **Survivorship**: `all`/`liq` tiers = current SET100 constituents;
  delisted names absent. The gapdn-deep `all`-tier result is the most
  exposed to this.
- **Cost model**: flat 30bp RT headline; `all`-tier real costs likely
  worse (thin names). Limit variants conservatively keep 30bp RT —
  real maker economics unknown, which is exactly why the passive-entry
  test was run on price improvement alone.
- **pm_open proxy**: open of the 14:00 1h bar ≈ 14:30 afternoon open
  (baseline-validated ~6bp on indexes, less verified on stocks); the
  weak 15m read leaves some window doubt.
- **Limit-fill modeling**: fill iff 14:00-bar low ≤ limit, entry at
  limit — standard 1h approximation; cannot see intra-bar path, but
  the adverse-selection direction is robust to that (any fill model
  that requires price to trade through the bid selects the same
  days).
- **Multiple testing**: +13 pre-registered variants (trials now 1119);
  gapdn-long's day-t ~5–7 survives scrutiny; everything marginal is
  noise-level by construction.
- **Effect recency**: 2024 stub negative; the effect is a 2025–26
  phenomenon — forward OOS may not persist.

## Reproduce

```bash
# data: set_intraday archive is gitignored; copy from tony-dell exec
# checkout (~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/data/set_intraday)
# or rsync it into the worktree at the same relative path
python3 -m venv /tmp/gapfade-venv && /tmp/gapfade-venv/bin/pip install pandas numpy
/tmp/gapfade-venv/bin/python experiments/trading-strategy-eval/session_gapfade_revival.py \
  --data experiments/gold-thb-usd-causality/data/set_intraday \
  --out docs/reports/trading-strategy-eval \
  --panel-cache /tmp/gapfade-panel.pkl
```

Panel build ~5 min (50,102 symbol-days); writes
`session-gapfade-revival-2026-12-18.json`.
