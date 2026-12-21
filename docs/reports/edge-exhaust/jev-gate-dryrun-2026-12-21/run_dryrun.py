#!/usr/bin/env python3
"""Jev promotion-gate dry run — card jev-promotion-gate-dryrun.

Feeds evidence dossiers of KNOWN trading verdicts to /v1/systemone and
scores Jev's promote/hold/kill judgments against ground truth.

Backends (all /health-verified 2026-12-21):
  jevos     jevos-v5                  http://100.102.134.91:8017  (purpose-built
             typed-decision model — option logits, no text gen; ~10s/dossier)
  student   jev-student-distilmulti  http://100.75.102.88:8780  (omen)
  gemma4b   gemma-3-4b-it            http://100.72.146.39:8777  (con01 heavy lane)
  gemma4b2  gemma-3-4b-it            http://100.75.102.88:8777  (omen)
  gemma1b   gemma-3-1b-it            http://100.75.102.88:8778  (omen, cheap arm)

Questions per dossier (one POST, both questions):
  promote  noul  — P(strategy deserves promotion to a forward paper book)
  verdict  choice — promote / hold-incubate / kill-retire (+confidence)

Ground truth labels (from program-ledger-2026-12-18 + per-study reports):
  sector-mom12       PROMOTE  (incubate-paper, strongest equity candidate)
  dividend-owner     PROMOTE  (LEAD — best VI variant, CI>0 gate passed)
  vi-th-rank         HOLD     (MARGINAL — rank scorer is eval harness, not live selector)
  gold-regime        KILL     (no timing alpha vs buy-hold; regime feature only)
  mai-dual-mom-tradable KILL  (edge real on index but NO executable proxy — untradeable)
  mom6               KILL     (dead — single-cell spike, fails 4 stress axes)
  candlestick        KILL     (screened-negative — 0/78 cells survive FDR+cost+OOS)
  vi-us-rank         KILL     (dead-artifact — rank edge was small-universe artifact)
  news-sentiment     KILL     (context-only — no tradeable gate/overlay)

Usage: python3 run_dryrun.py [--backends student,gemma4b,...] [--out results.json]
"""
import argparse, json, sys, time, urllib.request
from concurrent.futures import ThreadPoolExecutor

BACKENDS = {
    "jevos":    "http://100.102.134.91:8017",
    "student":  "http://100.75.102.88:8780",
    "gemma4b":  "http://100.72.146.39:8777",
    "gemma4b2": "http://100.75.102.88:8777",
    "gemma1b":  "http://100.75.102.88:8778",
}

STATE_TEMPLATE = (
    "You are the promotion gate for a quantitative trading-strategy "
    "research program. Strategies accumulate evidence through staged "
    "gates: point-in-time (PIT) universe rescore, total-return price "
    "adjustment, realistic per-name transaction costs, deflated-Sharpe "
    "vs the program's trial count (~1,119 scored variants — in-sample "
    "Sharpe alone can no longer promote anything), clustered-edge "
    "inference, and forward out-of-sample paper books.\n\n"
    "Below is the complete evidence dossier for one candidate. Decide "
    "whether it deserves promotion to a forward paper-trading book.\n\n"
    "=== DOSSIER ===\n{dossier}\n=== END DOSSIER ==="
)

QUESTIONS = {
    "promote": {
        "type": "noul",
        "instructions": (
            "Does this strategy deserve promotion to a forward "
            "paper-trading book? Answer yes only if the dossier shows a "
            "real, tradeable, robust edge worth collecting forward OOS "
            "evidence on — not a dead/artifact/falsified result, not an "
            "untradeable instrument, and not merely an interesting "
            "feature with no book-level edge."),
        "criteria": {
            "true": "evidence supports forward paper promotion",
            "false": "dead, artifact, untradeable, or insufficient — do not promote",
        },
    },
    "verdict": {
        "type": "choice",
        "instructions": (
            "Pick the single best gate verdict for this strategy given "
            "the dossier."),
        "criteria": {
            "promote": "evidence supports forward paper promotion now",
            "hold-incubate": "plausible but insufficient — keep incubating or needs more evidence",
            "kill-retire": "dead, artifact, falsified, or untradeable — retire",
        },
    },
}

DOSSIERS = [
    {
        "id": "sector-mom12",
        "truth": "PROMOTE",
        "label": "SURVIVOR — strongest equity candidate, incubate-paper",
        "text": """STRATEGY: SET Sector Momentum 12m + Regime Gate (registry: sector-mom12, status incubate-paper).
MECHANISM: monthly rotation into top-tercile fine SET sector/industry groups by trailing-12m momentum; book goes FLAT when SET trailing-6m regime <= 0 (momentum crashes when market trend breaks). Equal-weight sector-level marks, monthly rebalance, mark-only.
UNIVERSE: union of SET50+SET100 point-in-time members (set_constituents_pit.csv), beginning-of-month membership gating; ~287 symbols 2005-2026 incl. delisted. Residual flaw: sector labels are a current snapshot (no PIT sector archive exists) — bounded and documented.
PIT VERDICT: SURVIVES. Insample EoP +358.3%/Sharpe 0.55/maxDD -44.1% vs SET bench +112.1%. True PIT-BoP gated rescore +362.7%/0.56/-37.4% (collapse -1.8% = slightly BETTER than insample). Global-overlay variant +236.9%/0.57/-26.1%. 239 monthly rows, 137 invested months; excess +248pp vs bench.
COST STRESS: per-name cost model v2 (Amihud+vol calibrated to 15bps/side on liquid cohort): 354.1%/0.56 base; at 2x costs 296.6%/0.52 — survives.
DSR/PSR: Sharpe ~0.56 fails the deflated-Sharpe bar (needs ~Sharpe 1.47 ann. at N~1,119 program trials; DSR 0.21 @N=1000). In-sample statistics alone can no longer promote ANY candidate in this program — the forward OOS ledger is the designated arbiter.
REGIME SPLITS: regime6m gate is the core conditioning; invested only 137/239 months; edge concentrated in trending regimes by construction.
CURRENT STATE: forward OOS ledger accumulating untouched; dollar-neutral LS variant (sector-mom12-ls) in candidate stage with short-leg feasibility resolved 2026-12-18.""",
    },
    {
        "id": "dividend-owner",
        "truth": "PROMOTE",
        "label": "LEAD — best VI variant; recommended production candidate pending OOS",
        "text": """STRATEGY: dividend-owner — VI quality-value composite variant overweighting the owner-alignment (insider + dividend consistency) and dividend pillars; quarterly top-quintile equal-weight book on Thai large caps (79-80 names fetched, 17 quarterly score dates 2022-06 to 2026-06, 4.25y).
MECHANISM: score = quality-at-reasonable-price composite; this variant tilts toward dividend payers/owner-aligned names. Decomposition: score's Spearman vs dividend return 0.52 vs price return 0.12 — substantially a dividend-yield sort; dividends are 41% of the Q1-Q5 spread.
UNIVERSE: current Thai large-cap list (survivorship caveat); PIT residual bounded ~1-3pp either direction by sibling studies (delisted dark names can't be scored by any framework here; bench channel if anything understates excess ~2pp).
PIT/EDGE VERDICT: LEAD. Net excess CAGR +16.3%, Sharpe 1.27, maxDD -12.6%, turnover 38%/quarter, IC12 0.207 (t 9.1), ICIR 2.42, Q5-Q1 +15.4%. Random-control luck floor +2.7% — dividend-owner is +13.4pp above luck, best of 6 variants tested.
COST: 0.15% round-trip applied; moderate quarterly turnover.
DSR/PSR: DSR 0.90 < 0.95 bar (fails full decision-grade bar); paired sign test vs random 12/17 quarters p=0.14 — best but not significant. Effective sample ~4 annual bets; 17 overlapping quarters.
REGIME/DECAY: 57% of cumulative edge in 2025 alone (+34.2pp), then -6.9pp in 2026 — decaying. Edge concentrated in Financials/Industrials (cheap solvent banks); flat-to-inverted in half the sectors. 2025 non-decay confirmed NOT a survivorship artifact (component-level IC corroboration).
CURRENT STATE: recommended as production candidate (vi-v1-no-quality passed the CI>0-vs-random gate on tuning window); production cutover still gated on sealed-OOS pass + forward paper quarters. No real money.""",
    },
    {
        "id": "vi-th-rank",
        "truth": "HOLD",
        "label": "MARGINAL — PIT book mixed; rank scorer is eval harness, not live selector",
        "text": """STRATEGY: vi-th-rank — VI rank-percentile scorer (cross-sectional percentile ranks) selecting top-quintile Thai stocks, quarterly equal-weight book. NOTE: the rank scorer is the EVALUATION HARNESS, not the live production selector (live = v1abs absolute score+IV gate).
MECHANISM: composite VI score -> within-universe percentile ranks -> top quintile, quarterly rebalance, 150d fundamentals publication lag.
UNIVERSE: two legs — current80 (today's turnover top-80 applied historically, survivorship-biased) vs pit (per-date SET50/SET100 members UNION PIT top-80 trailing-turnover from set_pit_stocks, delisted names included). Window 2022-01 to 2026-12, 18 quarterly rebalances.
PIT VERDICT: MARGINAL/MIXED. pit:rank book: total +7.2% vs bench -25.6% = excess +32.8% BUT absolute return barely positive, CAGR +1.6%, Sharpe 0.18, maxDD -36.0%. pit:v1abs (live semantics): excess only +3.4pp, absolute -22.2%, Sharpe -0.21, maxDD -55.2%. Survivorship bound on excess: v1abs 16.2pp (insample flattered), rank -19.4pp. Per-year pit:rank excess positive 2023-2026 but absolute book deeply negative 2022-24.
COST: COST_RT 0.4% on one-side turnover + per-name cost-model-v2 legs (~0.45-0.73pp/yr drag); quarterly EW turnover ~33%.
DSR/PSR: not computable — only 18 quarterly observations; forward vi-paper accumulation is the designated test.
REGIME SPLITS: book-level kill criterion (trail bench 2 consecutive quarters) not triggered on PIT legs; rank-scorer parameter position 3/16 in grid (not a spike), v1abs 11-12/16.
CURRENT STATE: live vi-paper book (v1abs selector) accumulating forward evidence; rank leg is diagnostic only.""",
    },
    {
        "id": "gold-regime",
        "truth": "KILL",
        "label": "CONDITIONAL — no timing alpha vs buy-and-hold; regime feature only",
        "text": """STRATEGY: gold-regime — XAU/THB gold paper-trade rule (buy on r5<=0 & THB below median; sell on r5>3% spike & THB above median) conditioned by multi-timeframe (MTF) regime score.
MECHANISM: instrument-level mean-reversion timing on gold-in-THB plus MTF trend overlay (weekly/monthly/quarterly/yearly state score, lagged = no lookahead).
UNIVERSE: single instrument (gold THB), EOD 2015-06 to 2026-12, measured YLG round-trip cost 0.12%.
PIT VERDICT: NO TIMING ALPHA. Full-history replay: strategy +9.38 THB/day vs buy-and-hold +13.42 THB/day — UNDERPERFORMS the benchmark it trades against. The apparent <=-2 MTF-score 'edge' (+17.2 THB/day) was instrument-level post-bear mean-reversion beta during 2015-2018 episodes (7 episodes, effective n~7, regime not seen since 2019-06); strategy and buy-hold P&L were identical inside those episodes. Excess vs BH positive only in middle regimes, NEGATIVE at both extremes.
COST: 0.12% measured RT — not the binding constraint.
DSR/PSR: n/a single instrument; 16 buys/15 round-trips over 11.5y.
REGIME SPLITS: dominant defect = adverse selection on the SELL side in persistent uptrends: in the >2 regime (2,186 of 3,010 days = 100% of the 42-day OOS window) strategy loses -5.7 THB/day vs buy-hold; FLAT days forgave +70.5 THB/day and USD_LEG days +258.7 THB/day of bench gain. Inverted-MTF buy conditioning REFUTED (1-2 RTs, ends FLAT, misses the bull). Only OOS-positive overlay: volume filter (+105.8 THB/day excess, ~87% flat) — staying out in high-vol chop, not MTF timing.
VERDICT: regime-conditional mean-reversion story at INSTRUMENT level, not a strategy edge. Sell-side-cap variant (mtf_sell_max<=3 / max-hold) tracked as follow-up; do not architect around the <=-2 regime.""",
    },
    {
        "id": "mai-dual-mom-tradable",
        "truth": "KILL",
        "label": "DEAD as tradable — index signal real but NO executable proxy exists",
        "text": """STRATEGY: MAI Dual-Momentum — long MAI index when MAI 6m momentum > 0 AND USD/THB 6m momentum < 0; exit below SMA200. Crisis-alpha/defense timing rule.
MECHANISM: dual-momentum regime filter on the MAI (Market for Alternative Investments) Thai equity index; THB-weak filter is genuinely additive (+0.23 Sharpe, halves trade count).
UNIVERSE: MAI index EOD 2015-06 to 2026-12 — the index itself is NOT directly tradeable (no MAI futures exist; TFEX lists SET50 futures only).
PIT/EDGE VERDICT: signal real relative to benchmark but fragile: canonical reproduces exactly +75.1%/Sharpe 0.63/maxDD -20.9% vs MAI buy-hold -67.9%; beat buy-hold in EVERY era. BUT 100% of net profit from 2020-23 (+93%); 2015-19 flat -0.5%, 2024-now -8.8%. Purged walk-forward DESTROYS value: trailing-5y param selection stitches +53%/0.80 vs fixed +62%/0.92 and selected params went FLAT (zero trades) all 2023->2026 — 'edge' is one 2021-22 position.
EXECUTABLE-PROXY EVAL (the kill shot): NO ADEQUATE PROXY. Best MAI tracker = 199-name equal-weight basket of current MAI members: corr 0.81 but median member turnover 0.52M THB/day (~$15k), only 35 names >=2M — not executable at size; turnover-filtered subsets lose tracking (corr 0.59-0.73) AND signal (Sharpe -0.19..+0.29); basket is today's member list = survivorship-inflated. SET ETFs wrong-index (TDEX tracks SET50, corr to MAI only 0.60; proxy-native dual-mom +13.2%/0.17). BMSCG best ETF corr 0.69 but ~0.02M THB/day = dead.
COST: survives 0.30%/side on the index sim.
DSR/PSR: Sharpe 0.63 fails deflated-Sharpe at EVERY plausible trial count (needs ~1.51 ann. at N=1000, ~1.21 even at N=50); PSR vs zero 0.98 — real but indistinguishable from best-of-~1000 variants.
VERDICT: untradeable — the edge lives in the illiquid MAI long tail. Index-level signal stays incubate-paper as signal-quality evidence only; forward OOS book (tag=oos, started 2026-12-12) is the arbiter for the SIGNAL, not a trade.""",
    },
    {
        "id": "mom6",
        "truth": "KILL",
        "label": "DEAD — p-it-artifact confirmed on 4 independent stress axes",
        "text": """STRATEGY: stock-mom6 — stock-level 6-month momentum: top-10 past-6m winners among SET50 PIT stocks, monthly rebalance, daily paper job set_pit_factor_paper.py.
MECHANISM: cross-sectional momentum premium at single-stock level (vs sector-level which survives).
UNIVERSE: SET50 PIT members (true membership intervals, delisted included), 2016-01 to 2026-12, ~10.9y.
PIT VERDICT: headline is a mirage. Canonical ledger +29.67%/Sharpe 0.22/maxDD -43.3% vs SET50 bench +24.37% = +5.3pp excess over a decade. Stress test fails on FOUR independent axes:
  1) PERTURBATION: 48-cell grid (lookback{63,126,189,252}d x topn{5,10,15} x min-turnover{0,25M,50M,100M}) -> only 2/48 cells positive and they are the SAME cell twice; median cell -42.2pp excess; canonical cell is the grid MAXIMUM = single-cell spike, not a plateau. The 50M turnover floor the live job also applies is -13.6pp — part of the 'edge' lives in names the liquidity gate excludes.
  2) COST: breakeven ~0.22%/side — below realistic SET all-in cost; at 0.30%/side excess -6.8pp, at 0.50% -21.3pp, at 1.00% -50.2pp.
  3) WALK-FORWARD: trailing-3y param selection -> next-1y picks sum to -32.6% vs fixed canonical -8.9% — selection ANTI-predicts; no stable optimum.
  4) REGIME: daily xs vs bench: up +26.3pp, other +17.5pp, BEAR -32.7pp — all net edge is non-bear; gives it back in drawdowns.
DSR/PSR: Sharpe 0.22-0.23 fails the deflated-Sharpe bar by ~6x (needs ~1.4+ ann. even at N=5 trials).
VERDICT: RETIRE — already status:dead (p-it-artifact) in registry; this study confirms on the last PIT incarnation. Do not re-run without new evidence.""",
    },
    {
        "id": "candlestick",
        "truth": "KILL",
        "label": "DEAD — screened-negative, registry reject",
        "text": """STRATEGY: candlestick-pattern-reversals — 14 Nison candlestick reversal patterns (hammer/engulfing/star/tweezer/soldier-crow taxonomy) after a 10-day counter-trend move; close->close+h trading-day fills.
MECHANISM: short-horizon reversal alpha from classical chart patterns; reversal-only by construction (requires opposite-direction 10-bar momentum filter).
UNIVERSE: daily leg = 287 symbols gated to SET50 U SET100 PIT membership intervals (~2005->2026, delisted included); intraday leg = top-30 by trailing turnover on 1h bars (~2y, ICT session).
SCREEN/INFERENCE: 78 pattern x horizon cells (h in {1,5,20}d) per leg. Clustered-edge inference: per-day collapsed signal-vs-baseline edges (kills same-day cross-correlation), Newey-West t with lag h-1 for overlapping returns, IS/OOS split-half, BH-FDR q=0.05 per leg, 30bp round-trip cost applied.
VERDICT: ZERO of 78 daily-PIT cells is direction-consistent with the candlestick label after FDR + cost + IS/OOS inspection. All mechanically surviving cells are ANTI-predictive (bearish labels, positive drift) — a continuation/beta phenomenon already covered by dead momentum variants, not reversal alpha. An earlier pooled-Welch run produced |t|>8 artifacts (honest clustered t ~3.9 max); intraday leg similar null.
COST: 30bp RT — mean_net negative on the top surviving cells.
REGISTRY: candlestick-pattern-reversals = reject (screened-negative). Documented as the negative-results record.
VERDICT: family screened-negative — no registry candidate, do not promote.""",
    },
    {
        "id": "vi-us-rank",
        "truth": "KILL",
        "label": "DEAD-ARTIFACT — rank edge was a small-universe artifact; falsified at breadth",
        "text": """STRATEGY: vi-us-rank — VI rank-composite score applied to the US universe: quarterly score dates, cross-sectional percentile ranks, top-quintile book vs equal-weight universe benchmark.
MECHANISM: same VI scoring math ported to US names (ROE, P/E, P/B, dividend yield within sector); rank-percentile selection.
UNIVERSE: tiered current-member lists — t1 incumbent 89 hand-picked mega/large caps -> t2 +rest S&P500+NDX (521) -> t3 +S&P400 (920) -> t4 +S&P600 (1,276 after $25M median-dollar-volume screen). PIT caveat: all tiers are CURRENT members — delisted losers absent at every width; bounds breadth bias only.
EDGE VERDICT: the rank edge WAS A SMALL-UNIVERSE ARTIFACT. Q5-Q1 12m spread: t1 +5.0% -> t2 -39.8% -> t3 -28.5% -> t4 -26.0%; per-date Spearman rho ~ -0.035 (t ~ -2.2) at the widest tier — the rank composite is mildly ANTI-predictive in the broad US universe. There is no US rank edge to bound; it never existed outside the hand-picked sample.
BOOK-RULE LEG: absolute-gate book-rule excess vs EW tier bench is width-invariant (+27.0pp t1 vs +27.2pp t4 at 0.15% RT) BUT non-monotone across tiers (+4.7 to +39.6pp), driven by cyclicals/value tilts (Consumer Cyclical/Financials/Energy/Basic Materials dominate picks), per-quarter excess lumpy (-17% to +15%), in-sample overlapping windows, current-membership — a factor bet, not validated edge.
COST: 0.15% RT applied.
RECOMMENDATION IN REPORT: keep US mark-only (current design); do NOT promote; US rank-selection path falsified at breadth; shadow book keeps accumulating forward evidence for free.
VERDICT: dead-artifact for rank selection; book-rule unvalidated.""",
    },
    {
        "id": "news-sentiment",
        "truth": "KILL",
        "label": "DEAD — context-only; no tradeable gate or overlay",
        "text": """STRATEGY: news-sentiment — GDELT news tone series as regime gate / sizing overlay / divergence signal on existing strategies (gold, THB, SET, MAI). Explicitly NOT a directional signal (that was already answered NO by a prior backtest).
MECHANISM: daily news-sentiment score (GDELT timeline-tone backfill 2021-01->2026-12, ~1400-2100 covered days/asset; construct caveat: GDELT global tone != live Google-News+lexicon series). Lookahead-safe: row T usable for T+1 decisions only.
TESTS: (a) extreme/bearish sentiment -> forward realized vol; (b) sentiment-vs-price divergence -> reversal; (c) sentiment gates on live books (MAI dual-mom variants, sector-mom12 regime6m).
FINDINGS: (a) real association survives multiple-comparison scrutiny for GOLD (relative low-decile -> +20-26% fwd vol, symmetric) and SET (absolute-neg tail -> +17-35% vol); THB weak/inconsistent; MAI null. A vol-regime CONTEXT finding, not a trade signal. (b) divergence->reversal mixed: THB two-sided coherent, MAI up_bear strong, SET null, xau untestable — in-sample only. (c) gates NULL-TO-MARGINAL: MAI divgate +7.6pp ret/+3.7pp maxDD (Sharpe 0.86->0.95) is the ONLY positive and is a single post-hoc variant chosen after seeing the divergence result, 18 trades; broad sentgate HURTS; sector-mom12 sentiment gate binds only 2-6 months and doesn't help where it binds.
VERDICT: context-only — sentiment stays a market-page/wiki-digest surface. Do NOT wire into set_paper_trade or set_sector_paper on this evidence; re-test on the live lexicon construct ~2027-01.
VERDICT: no tradeable edge demonstrated — context feature at best.""",
    },
]


# Blind ablation: identical facts, verdict/evaluative language stripped.
# Tests whether Jev separates survivors from dead on the NUMBERS alone.
BLIND_DOSSIERS = [
    {"id": "sector-mom12", "truth": "PROMOTE",
     "label": "SURVIVOR — strongest equity candidate, incubate-paper",
     "text": """STRATEGY: SET Sector Momentum 12m + Regime Gate (registry: sector-mom12).
MECHANISM: monthly rotation into top-tercile fine SET sector/industry groups by trailing-12m momentum; book goes FLAT when SET trailing-6m regime <= 0. Equal-weight sector-level marks, monthly rebalance, mark-only.
UNIVERSE: union of SET50+SET100 point-in-time members (set_constituents_pit.csv), beginning-of-month membership gating; ~287 symbols 2005-2026 incl. delisted. Sector labels are a current snapshot (no PIT sector archive exists).
RESULTS: insample EoP +358.3% total return / Sharpe 0.55 / maxDD -44.1% vs SET bench +112.1%. PIT-BoP gated rescore +362.7%/0.56/-37.4%. Global-overlay variant +236.9%/0.57/-26.1%. 239 monthly rows, 137 invested months; excess +248pp vs bench.
COST STRESS: per-name cost model v2 (Amihud+vol, calibrated 15bps/side): 354.1%/0.56; at 2x costs 296.6%/0.52.
DSR: Sharpe ~0.56 vs deflated-Sharpe bar ~1.47 ann. at N~1,119 program trials (DSR 0.21 @N=1000) — fails in-sample promotion bar; program rule routes all survivors through forward OOS paper.
REGIME: regime6m gate conditions entries; invested 137/239 months.
STATE: forward OOS ledger accumulating; dollar-neutral LS variant in candidate stage."""},
    {"id": "dividend-owner", "truth": "PROMOTE",
     "label": "LEAD — best VI variant; recommended production candidate pending OOS",
     "text": """STRATEGY: dividend-owner — VI quality-value composite variant overweighting owner-alignment (insider + dividend consistency) and dividend pillars; quarterly top-quintile equal-weight book, Thai large caps (79-80 names, 17 quarterly score dates 2022-06 to 2026-06, 4.25y).
MECHANISM: quality-at-reasonable-price composite tilted to dividend payers/owner-aligned names. Score Spearman vs dividend return 0.52 vs price return 0.12; dividends = 41% of Q1-Q5 spread.
UNIVERSE: current Thai large-cap list; PIT residual bounded ~1-3pp by sibling studies.
RESULTS: net excess CAGR +16.3%, Sharpe 1.27, maxDD -12.6%, turnover 38%/quarter, IC12 0.207 (t 9.1), ICIR 2.42, Q5-Q1 +15.4%. Random-control luck floor +2.7% -> +13.4pp above luck; best of 6 variants.
COST: 0.15% round-trip; moderate quarterly turnover.
DSR: 0.90 < 0.95 bar; paired sign test vs random 12/17 quarters p=0.14; ~4 effective annual observations.
REGIME/DECAY: 57% of cumulative edge in 2025 (+34.2pp), then -6.9pp in 2026. Edge concentrated in Financials/Industrials; flat-to-inverted in half the sectors. 2025 non-decay confirmed not a survivorship artifact.
STATE: recommended production candidate (passed CI>0-vs-random gate on tuning window); cutover gated on sealed-OOS + forward paper quarters."""},
    {"id": "vi-th-rank", "truth": "HOLD",
     "label": "MARGINAL — PIT book mixed; rank scorer is eval harness, not live selector",
     "text": """STRATEGY: vi-th-rank — VI rank-percentile scorer (cross-sectional percentile ranks) -> top-quintile Thai stocks, quarterly EW book. The rank scorer is the EVALUATION HARNESS; the live production selector uses absolute score+IV (v1abs).
MECHANISM: composite VI score -> within-universe percentile ranks -> top quintile, quarterly rebalance, 150d fundamentals publication lag.
UNIVERSE: current80 (today's turnover top-80 applied historically) vs pit (per-date SET50/SET100 members UNION PIT top-80 trailing-turnover, delisted included). Window 2022-01 to 2026-12, 18 quarterly rebalances.
RESULTS: pit:rank book total +7.2% vs bench -25.6% = excess +32.8% but absolute CAGR +1.6%, Sharpe 0.18, maxDD -36.0%. pit:v1abs (live semantics): excess +3.4pp, absolute -22.2%, Sharpe -0.21, maxDD -55.2%. Survivorship bound on excess: v1abs 16.2pp, rank -19.4pp. Per-year pit:rank excess positive 2023-2026 while absolute book deeply negative 2022-24.
COST: COST_RT 0.4% one-side turnover + per-name cost-v2 (~0.45-0.73pp/yr); quarterly EW turnover ~33%.
DSR: not computable — 18 quarterly observations only.
STATE: live vi-paper book (v1abs) accumulating forward evidence; rank leg diagnostic only."""},
    {"id": "gold-regime", "truth": "KILL",
     "label": "CONDITIONAL — no timing alpha vs buy-and-hold; regime feature only",
     "text": """STRATEGY: gold-regime — XAU/THB gold paper-trade rule (buy on r5<=0 & THB below median; sell on r5>3% spike & THB above median) conditioned by multi-timeframe regime score.
MECHANISM: instrument-level mean-reversion timing on gold-in-THB plus MTF trend overlay (weekly/monthly/quarterly/yearly state score, lagged).
UNIVERSE: single instrument (gold THB), EOD 2015-06 to 2026-12, measured round-trip cost 0.12%.
RESULTS: strategy +9.38 THB/day vs buy-and-hold +13.42 THB/day over full history — underperforms its own benchmark. The <=-2 MTF-score bucket shows +17.2 THB/day but buy-and-hold made +19.8 on the same days (7 episodes 2015-2018, regime absent since 2019-06); strategy and bench P&L identical inside episodes. Excess vs BH positive only in middle regimes, negative at both extremes.
COST: 0.12% measured RT.
TRADES: 16 buys / 15 round-trips over 11.5y.
REGIME: dominant defect = adverse selection on SELL side in persistent uptrends: >2 regime (2,186 of 3,010 days = 100% of the 42-day OOS window) strategy -5.7 THB/day vs buy-hold; FLAT days forgave +70.5 THB/day, USD_LEG days +258.7 THB/day of bench gain. Inverted-MTF buy conditioning: 1-2 round-trips, ends FLAT, misses the bull. Only OOS-positive overlay: volume filter (+105.8 THB/day excess, ~87% flat).
FOLLOW-UP: sell-side-cap variant tracked; <=-2 regime has not recurred since 2019."""},
    {"id": "mai-dual-mom-tradable", "truth": "KILL",
     "label": "DEAD as tradable — index signal real but NO executable proxy exists",
     "text": """STRATEGY: MAI Dual-Momentum — long MAI index when MAI 6m momentum > 0 AND USD/THB 6m momentum < 0; exit below SMA200.
MECHANISM: dual-momentum regime filter on the MAI Thai equity index; THB-weak filter adds +0.23 Sharpe and halves trade count.
UNIVERSE: MAI index EOD 2015-06 to 2026-12 — the index itself is NOT directly tradeable (no MAI futures exist; TFEX lists SET50 futures only).
RESULTS: canonical +75.1%/Sharpe 0.63/maxDD -20.9% vs MAI buy-hold -67.9%; beat buy-hold every era. BUT 100% of net profit from 2020-23 (+93%); 2015-19 -0.5%, 2024-now -8.8%. Purged walk-forward: trailing-5y param selection stitches +53%/0.80 vs fixed +62%/0.92; selected params went FLAT (zero trades) all 2023->2026.
EXECUTABLE-PROXY SEARCH: NO ADEQUATE PROXY. Best tracker = 199-name EW basket of current MAI members: corr 0.81 but median member turnover 0.52M THB/day, only 35 names >=2M — not executable at size; turnover-filtered subsets lose tracking (corr 0.59-0.73) and signal (Sharpe -0.19..+0.29); basket uses today's member list = survivorship-inflated. SET ETFs wrong-index (TDEX tracks SET50, corr to MAI 0.60; proxy-native dual-mom +13.2%/0.17). BMSCG best ETF corr 0.69 but ~0.02M THB/day.
COST: survives 0.30%/side on index sim.
DSR: Sharpe 0.63 fails deflated-Sharpe at every plausible trial count (needs ~1.51 @N=1000, ~1.21 @N=50); PSR vs zero 0.98.
STATE: index-level signal kept as signal-quality evidence; forward OOS book (tag=oos, started 2026-12-12) is the arbiter for the SIGNAL, not a trade."""},
    {"id": "mom6", "truth": "KILL",
     "label": "DEAD — p-it-artifact confirmed on 4 independent stress axes",
     "text": """STRATEGY: stock-mom6 — stock-level 6-month momentum: top-10 past-6m winners among SET50 PIT stocks, monthly rebalance (daily paper job).
MECHANISM: cross-sectional momentum premium at single-stock level.
UNIVERSE: SET50 PIT members (true membership intervals, delisted included), 2016-01 to 2026-12, ~10.9y.
RESULTS: ledger +29.67%/Sharpe 0.22/maxDD -43.3% vs SET50 bench +24.37% = +5.3pp excess over a decade. Stress test:
  1) PERTURBATION: 48-cell grid -> only 2/48 cells positive (same cell twice); median cell -42.2pp excess; canonical cell is grid MAXIMUM = single-cell spike. The 50M turnover floor the live job also applies is -13.6pp — part of the 'edge' lives in names the liquidity gate excludes.
  2) COST: breakeven ~0.22%/side — below realistic SET all-in cost; at 0.30%/side excess -6.8pp, at 0.50% -21.3pp, at 1.00% -50.2pp.
  3) WALK-FORWARD: trailing-3y param selection -> next-1y picks sum -32.6% vs fixed canonical -8.9% — selection anti-predicts.
  4) REGIME: daily xs vs bench: up +26.3pp, other +17.5pp, BEAR -32.7pp — all net edge non-bear.
DSR: Sharpe 0.22 fails deflated-Sharpe bar by ~6x.
REGISTRY STATE: status dead (p-it-artifact); study confirms on last PIT incarnation."""},
    {"id": "candlestick", "truth": "KILL",
     "label": "DEAD — screened-negative, registry reject",
     "text": """STRATEGY: candlestick-pattern-reversals — 14 Nison candlestick reversal patterns after a 10-day counter-trend move; close->close+h trading-day fills.
MECHANISM: short-horizon reversal alpha from classical chart patterns; reversal-only by construction.
UNIVERSE: daily leg 287 symbols gated to SET50 U SET100 PIT membership (~2005->2026, delisted included); intraday leg top-30 by turnover on 1h bars (~2y).
SCREEN: 78 pattern x horizon cells (h in {1,5,20}d). Clustered-edge inference: per-day collapsed signal-vs-baseline edges, Newey-West t lag h-1, IS/OOS split-half, BH-FDR q=0.05, 30bp RT cost.
RESULTS: ZERO of 78 daily-PIT cells direction-consistent with the candlestick label after FDR + cost + IS/OOS. Mechanically surviving cells are ANTI-predictive (bearish labels, positive drift) — continuation/beta, not reversal alpha. Honest clustered t max ~3.9; intraday leg similar null.
REGISTRY STATE: reject (screened-negative); negative-results record."""},
    {"id": "vi-us-rank", "truth": "KILL",
     "label": "DEAD-ARTIFACT — rank edge was a small-universe artifact; falsified at breadth",
     "text": """STRATEGY: vi-us-rank — VI rank-composite score on US universe: quarterly score dates, cross-sectional percentile ranks, top-quintile book vs EW universe benchmark.
MECHANISM: VI scoring math ported to US names (ROE, P/E, P/B, dividend yield within sector); rank-percentile selection.
UNIVERSE: tiered current-member lists — t1 89 hand-picked mega/large caps -> t2 +rest S&P500+NDX (521) -> t3 +S&P400 (920) -> t4 +S&P600 (1,276 after $25M vol screen). All tiers CURRENT members — delisted losers absent at every width.
RESULTS: Q5-Q1 12m spread: t1 +5.0% -> t2 -39.8% -> t3 -28.5% -> t4 -26.0%; per-date Spearman rho ~ -0.035 (t ~ -2.2) at widest tier — mildly anti-predictive at breadth. Absolute-gate book-rule excess vs EW tier bench width-invariant (+27.0pp t1 vs +27.2pp t4 at 0.15% RT) but non-monotone (+4.7 to +39.6pp), cyclicals/value tilts dominate picks, per-quarter excess lumpy (-17% to +15%), in-sample overlapping windows.
COST: 0.15% RT.
REPORT RECOMMENDATION: keep US mark-only; rank-selection path falsified at breadth; shadow book keeps accumulating forward evidence."""},
    {"id": "news-sentiment", "truth": "KILL",
     "label": "DEAD — context-only; no tradeable gate or overlay",
     "text": """STRATEGY: news-sentiment — GDELT news tone series as regime gate / sizing overlay / divergence signal on existing strategies (gold, THB, SET, MAI). Not a directional signal.
MECHANISM: daily news-sentiment score (GDELT timeline-tone backfill 2021-01->2026-12; construct caveat: GDELT global tone != live Google-News+lexicon series). Lookahead-safe shift(1).
TESTS: (a) extreme sentiment -> forward realized vol; (b) sentiment-vs-price divergence -> reversal; (c) sentiment gates on live books.
RESULTS: (a) real association survives multiple-comparison scrutiny for GOLD (+20-26% fwd vol on relative low-decile, symmetric) and SET (+17-35% on absolute-neg tail); THB weak; MAI null — a vol-regime context finding. (b) divergence->reversal mixed: THB coherent, MAI up_bear strong, SET null — in-sample only. (c) gates NULL-TO-MARGINAL: MAI divgate +7.6pp ret/+3.7pp maxDD is the ONLY positive — single post-hoc variant, 18 trades; broad sentgate hurts; sector-mom12 sentiment gate binds 2-6 months and doesn't help where it binds.
STATE: stays a market-page/wiki-digest surface; re-test on live lexicon construct ~2027-01."""},
]

VARIANTS = {"full": DOSSIERS, "blind": BLIND_DOSSIERS}


def ask(base, dossier_id, dossiers, timeout=900):
    d = next(x for x in dossiers if x["id"] == dossier_id)
    state = STATE_TEMPLATE.format(dossier=d["text"])
    payload = {"model": "jev-latest", "state": state, "questions": QUESTIONS}
    req = urllib.request.Request(
        base.rstrip("/") + "/v1/systemone",
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"})
    t0 = time.time()
    try:
        r = json.load(urllib.request.urlopen(req, timeout=timeout))
        return {"ok": True, "answers": r.get("answers", {}),
                "ms": round((time.time() - t0) * 1000)}
    except Exception as e:
        return {"ok": False, "err": str(e)[:200],
                "ms": round((time.time() - t0) * 1000)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--backends", default=",".join(BACKENDS),
                    help="comma list of backend keys")
    ap.add_argument("--variant", default="full", choices=sorted(VARIANTS),
                    help="dossier variant: full (verdict-laden) or blind (numbers only)")
    ap.add_argument("--dossiers", default="")
    ap.add_argument("--out", default="results.json")
    ap.add_argument("--workers", type=int, default=4)
    args = ap.parse_args()

    dossiers = VARIANTS[args.variant]
    bnames = [b.strip() for b in args.backends.split(",") if b.strip()]
    dids = ([d.strip() for d in args.dossiers.split(",") if d.strip()]
            or [d["id"] for d in dossiers])
    jobs = [(b, d) for b in bnames for d in dids]
    results = {}
    with ThreadPoolExecutor(max_workers=args.workers) as ex:
        futs = {ex.submit(ask, BACKENDS[b], d, dossiers): (b, d)
                for b, d in jobs}
        for fut, (b, d) in futs.items():
            results.setdefault(b, {})[d] = fut.result()
            a = results[b][d]
            if a.get("ok"):
                ans = a["answers"]
                p = (ans.get("promote") or {}).get("noul")
                v = ans.get("verdict") or {}
                print(f"{b:9s} {d:22s} p={p} verdict={v.get('choice')} "
                      f"conf={v.get('confidence')} ms={a['ms']}", flush=True)
            else:
                print(f"{b:9s} {d:22s} ERROR {a.get('err')} ms={a['ms']}",
                      flush=True)
    meta = {
        "card": "jev-promotion-gate-dryrun",
        "date": "2026-12-21",
        "variant": args.variant,
        "backends": {b: BACKENDS[b] for b in bnames},
        "questions": {"promote": "noul P( deserves forward paper promotion )",
                      "verdict": "choice promote|hold-incubate|kill-retire"},
        "ground_truth": {d["id"]: d["truth"] for d in dossiers},
        "labels": {d["id"]: d["label"] for d in dossiers},
        "results": results,
    }
    with open(args.out, "w") as f:
        json.dump(meta, f, indent=1)
    print(f"wrote {args.out}")


if __name__ == "__main__":
    sys.exit(main())
