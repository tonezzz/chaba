# News-sentiment overlay/gate eval — 2026-12-14

Card `god-news-event-overlay` (OPS-2456). Question: does the daily
news-sentiment series help as a **regime gate / sizing overlay** on
existing Gods — not as a directional signal (that was already answered
NO/weak-n.s. by `sentiment-backfill-backtest`, OPS-2290)?

**Verdict: context-only.** One real association survives multiple-
comparison scrutiny (sentiment → forward volatility, gold/SET), but no
gate variant shows a robust tradeable improvement. Sentiment stays a
context surface (market page + wiki digest). Nothing here earns God
status; nothing should be wired into live strategies on this evidence.

## Data & method

- Sentiment: `data/news_sentiment_{xau,thb,set}_hist.csv` — GDELT
  timeline-tone backfill, 2021-01-01 → 2026-12-13 (~1400-2100 covered
  days/asset after masking `n_headlines==0` rows as missing, not
  neutral). **Construct seam:** GDELT global tone ≠ the live
  Google-News + lexicon series; results are construct-specific and must
  be re-tested on the live scorer (~2027-01, per the backfill card's
  follow-up).
- Lookahead: sentiment row T usable for T+1 decisions only (ffill +
  shift(1) on each asset's trading calendar — same convention as
  `set_backtest.load_sentiment`).
- Script: `experiments/gold-thb-usd-causality/research/
  sentiment_overlay_eval.py` (committed; ran on tony-dell exec venv
  against the live data dir; raw output archived alongside this report
  as `news-sentiment-overlay-eval-2026-12-14.json`).
- xau caveat: the GDELT gold series is bullish-skewed (mean +0.20,
  min −0.12 after masking) — "extreme negative" barely exists in
  absolute terms, so xau reads rely on *relative* states (bottom-decile
  / z<−1 vs trailing year).

## (a) Does extreme/bearish sentiment predict higher forward vol?

Forward realized vol = std of next h daily log returns, h ∈ {5,10,21},
compared state-vs-rest on sentiment-covered days only. `n_episodes` =
count of consecutive-day runs (honest effective-n; sentiment clusters).

| asset | state | horizon | vol ratio | Welch p | n_days/episodes |
|---|---|---|---|---|---|
| xau | rel_low10 (bottom decile vs trailing yr) | 5/10/21 | **1.20 / 1.26 / 1.20** | ≤1e-5 | ~208/84 |
| xau | z_neg1 | 5/10/21 | 1.14 / 1.20 / 1.15 | ≤2e-5 | ~268/107 |
| xau | rel_high90 (good news) | 5/10/21 | **0.94 / 0.93 / 0.92** | ≤5e-3 | ~269/129 |
| set | abs_neg10 (score ≤ −0.10) | 5/10/21 | **1.35 / 1.20 / 1.17** | 0.0007/0.005/0.002 | ~84/33 |
| thb | rel_low10 / z_neg1 | 10/21 | 1.06 / 1.10 | ~3e-5–6e-5 | ~190/60 |
| thb | abs_neg10 | 10/21 | **0.77 / 0.88 (inverted)** | 0.0002/0.055 | 33/12 |
| mai | all states | all | ≈1.0 (null) | n.s. except z_neg1 h5 +8.8% p=0.026 | — |

Reading: **yes for gold and SET index, weakly for THB, null for MAI.**
The xau result is the cleanest — symmetric (bad-news decile → +20-25%
vol, good-news decile → −7% vol), survives ~60-test multiple-
comparison scrutiny, and was independently re-verified with a separate
pandas computation (low-decile fwd-21d vol 0.0113 vs 0.0089 rest).
SET's absolute-negative tail (score ≤ −0.10, 33 episodes) shows +17-35%
vol. THB's *relative* states show +6-10% at h10/h21, but its tiny
absolute-negative tail (12 episodes) oddly predicts *calmer* vol —
treat as noise. MAI null.

Caveat: this is associational, in-sample, on the GDELT construct. A
"reduce size when sentiment is unusually bad" overlay is plausible for
gold but unproven on the live scorer.

## (b) Does price-up + sentiment-down precede reversals?

Divergence = aligned 10d momentum > 0 while sentiment < 0 (mirror:
momentum < 0 & sentiment > 0). Aligned direction = the direction
sentiment calls bullish (THB uses baht-strength = 1/USDTHB). Contrast =
same momentum sign, sentiment agreeing. Forward returns h ∈ {5,10,21}.

| asset | divergence | h | fwd mean vs base | p_fwd<0 vs base | Welch p | n/episodes |
|---|---|---|---|---|---|---|
| thb | up_bear (baht↑, news↓) | 10/21 | **−0.20%/−0.55% vs +0.17%/+0.10%** | 0.57/0.58 vs ~0.48 | 0.0015/0.001 | 221/81 |
| thb | dn_bull (baht↓, news↑) | 5/10 | −0.04%/−0.04% vs −0.28%/−0.42% | — | 0.0009/0.0004 | ~517/130 |
| mai | up_bear (MAI↑, SET-news↓) | 5/10/21 | **−0.60%/−0.72%/−0.80% vs +0.71%/+0.99%/+1.19%** | ~0.54-0.60 vs ~0.40-0.44 | ≈0/0.0004 | 181/66 |
| set | both | all | ≈0 deltas | — | all n.s. (≥0.08) | ~215/82 |
| xau | — | — | **untestable**: sentiment never ≤ 0 → ~0 up_bear events; dn_bull base n=2-3 degenerate | — | — | — |

Reading: **mixed-positive.** THB shows the cleanest two-sided result —
divergence resolves toward the *sentiment* direction (bearish news into
a baht rally → forward baht return negative; bullish news into a baht
slide → shallower losses). MAI shows a strong up_bear reversal
(−0.8% vs +1.2% at h21, p≈4e-4, 66 episodes) — corroborated by the C1
`divgate` variant below. SET index null; xau untestable on this
construct (its tone series never goes negative).

## (c) Gate test on MAI dual-mom and sector-mom12

### MAI dual-mom (D_dual_mom rule, covered window 2021-01-05 → 2026-12-11, 1437d, fresh flat start)

| variant | ret % | CAGR % | Sharpe | maxDD % | trades | Δret vs D (pp) | ΔmaxDD vs D (pp) |
|---|---|---|---|---|---|---|---|
| D_dual_mom (baseline) | +60.3 | +8.3 | 0.86 | −20.9 | 23 | — | — |
| F_sentgate floor .10 (prior eval) | +52.6 | +7.4 | 0.78 | −24.1 | 23 | **−7.7** | −3.2 |
| F_sentgate floor .20 | +61.6 | +8.4 | 0.88 | −20.3 | 22 | +1.3 | +0.6 |
| entry_veto_tail20 (new: veto only score≤−.20, no sent exit) | +61.6 | +8.4 | 0.88 | −20.3 | 22 | +1.3 | +0.6 |
| **divgate_sent_nonneg (new: entries require sent ≥ 0)** | **+67.9** | **+9.1** | **0.95** | **−17.2** | 18 | **+7.6** | **+3.7** |
| size_sent (new: 1.0/0.5/0 sizing on sent sign & ≤−.20 tail) | +54.1 | +7.6 | 0.87 | −19.4 | — | −6.2 | +1.5 |
| E_buy_hold | −39.4 | — | — | — | — | — | — |

`size_sent` avg exposure 0.229 (dual-mom is selective; the sizing
overlay mostly sits flat anyway). Cross-check vs the OPS-2290 eval:
D +60.3 vs their +56.4 and E −39.35 vs −39.4 — same ballpark (small
drift from `n_headlines==0` masking + refreshed prices); machinery
verified.

Reading: the broad sentgate (.10) **hurts** — consistent with the
prior eval's floor-sensitivity collapse. The tail-only veto is neutral.
`divgate` is the one positive (+7.6pp ret, +3.7pp maxDD, Sharpe
0.86→0.95) and it matches test (b)'s MAI up_bear finding — but it is a
**single in-sample variant chosen after seeing the divergence result**,
with only 18 trades. Interesting enough to watch, not enough to wire
in. `size_sent` is a wash (−6pp ret for +1.5pp maxDD).

### sector-mom12 (fine-sector top-tercile mom12 + regime6m, the registered variant)

Sentiment gate = flat month when month-end (shifted) SET sentiment <
−floor. The SET series is a trailing-7d mean — too smooth to produce
extreme months.

| variant | full ret % (2005→) | cov ret % (2021→, 71m) | sent-blocked months (full/cov) |
|---|---|---|---|
| ungated | +273.7 | −22.8 | 0/0 |
| regime6m (registered) | +279.0 | −8.5 | 0/0 |
| regime6m + sentgate .10 | +263.9 | −12.1 | 2/2 |
| regime6m + sentgate .20 | +279.0 | −8.5 | 0/0 |
| ungated + sentgate .10 | +266.8 | −24.3 | 6/6 |

Reading: **null.** The gate binds 2-6 months out of 263 (71 in the
covered window) and where it binds it doesn't help (cov −12.1 vs −8.5).
Monthly sector rotation is the wrong frequency for a smooth daily
sentiment series — the overlay has no purchase here.

## Verdict & recommendations

- **(a) vol regime: weak-positive** — real, symmetric, multiple-
  comparison-surviving for xau (relative states) and set (absolute
  tail). Candidate use: sizing/regime context for gold, NOT a trade
  signal. Re-test on the live lexicon construct before any use.
- **(b) divergence→reversal: mixed** — THB two-sided coherent, MAI
  up_bear strong (corroborated by C1 divgate), SET null, xau
  untestable. In-sample only.
- **(c) gates: null-to-marginal** — MAI `divgate` +7.6pp is the only
  positive and it's a post-hoc single variant; sector-mom12 gate never
  binds usefully. Do NOT wire sentiment into `set_paper_trade` or
  `set_sector_paper` on this evidence.
- **Overall: context-only.** The market-page/wiki-digest surface stays
  exactly as valuable as before — this eval confirms sentiment is not
  (yet) a God, gate, or sizing overlay on the GDELT construct.
- Follow-up already queued by the backfill card: re-run this eval +
  `score_window.py`/`set_backtest.py` on the **live** sentiment series
  once ~30d+ coverage exists (~2027-01). The vol-regime and MAI-
  divergence hypotheses are the two worth carrying into that re-test.
