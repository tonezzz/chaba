# VI-US survivorship-bias bound — wider-universe rescore — 2026-12-15

Card `edge-exhaust-vi-us-universe-bound` (OPS-2544) · Machine-readable
artifact: `vi-us-universe-bound-2026-12-15.json` (same dir) · Evidence
dir: `vi-us-universe-bound-2026-12-15/` (tier lists, per-tier PIT
backtests, rule-faithful replays, t4 EDGAR scores).

**Question:** the US sleeve showed ~zero edge in `vi-backtest.py` on a
~89-name survivorship-biased large-cap list. Does widening the universe
(S&P 400 mid → S&P 600 small) change the answer, and by how much?

## Verdict

**The survivorship question is answered — and it cuts both ways:**

- **Rank-score edge was a small-universe artifact.** The incumbent
  89-name list's Q5−Q1 spread (+5.0%/12m) does not survive widening:
  the full S&P 500+NDX tier already shows **−39.8%**, and the widest
  tier (≈S&P 1500) **−26.0%** with per-date Spearman ρ ≈ −0.035
  (t ≈ −2.2). The rank composite is mildly *anti*-predictive in the
  broad US universe — there is no US rank edge to "bound"; it was
  never there outside the hand-picked mega-cap sample.
- **The absolute-gate book-rule excess is width-invariant — but it is
  a factor bet, not validated edge.** Book excess vs EW tier bench is
  +27.0pp (t1) vs +27.2pp (t4) at 0.15% RT — delta **−0.2pp ≈ 0** —
  positive in every tier (+4.7 to +39.6pp) but non-monotone and driven
  by cyclicals/value tilts (Consumer Cyclical / Financials / Energy /
  Basic Materials dominate selections; per-period excess vs bench is
  lumpy, −17% to +15% per quarter). In-sample, overlapping-window,
  current-membership — the live shadow book remains the arbiter.
- **Recommendation: keep US mark-only (current design). Do not
  promote; the US rank-selection path is falsified at breadth.** No
  further US rank-score work is warranted; the absolute-gate shadow
  book keeps accumulating forward evidence for free.

## 1. Universe tiers (task 1)

Source: Wikipedia constituent lists (same family as
`vi-us-universe.py`), fetched **2026-12-15** — S&P 500 (503),
Nasdaq-100 (101), S&P 400 (400), S&P 600 (601); cache
`data/vi-us/constituents-tiers.json` with `fetched_at`. Builder:
`scripts/vi-us-universe-tiers.py`.

Liquidity screen (same as `vi-us-universe.py`): median daily dollar
volume over trailing 63 bars ≥ $25M, applied to **added** names only —
t1 is kept verbatim so results stay comparable with the published
`vi-backtest-2026-12-13` US leg.

| tier | composition | constituents | after $25M $vol screen |
|---|---|---|---|
| t1 | incumbent `US_TICKERS` verbatim | 89 | 89 (unscreened) |
| t2 | t1 + rest of S&P 500 + NDX-100 | 521 | 521 |
| t3 | t2 + S&P 400 | 920 | 920 |
| t4 | t3 + S&P 600 | 1,518 | **1,276** |

(S&P 600 pass rate ≈ 59%; 234 sub-$25M + 8 fetch errors dropped.)
Committed symbol lists: `vi-us-universe-bound-2026-12-15/tier-t{1..4}.json`.

**PIT caveat (unchanged, now quantified):** all tiers are *current*
members — delisted losers are absent at every width. This bounds
*breadth* bias only; true PIT membership needs paid data (residual,
documented in `vi-us-universe.py` and the OPS-2407 design report).

## 2. Per-tier results (task 2)

Two instruments, both PIT-safe paths (see §5):

**(a) Rank-composite score** — `vi-backtest.py --no-th --us-file`,
18 quarter-end score dates 2022-06-30…2026-09-30, 150d publication
lag, cross-sectional percentile ranks within tier×date, adjclose
forward returns, EW-universe bench:

| tier | n_obs | ρ/date 3m | ρ/date 12m | Q5−Q1 3m | Q5−Q1 12m | hit% 12m |
|---|---|---|---|---|---|---|
| t1 | 1,574 | +0.050 | +0.041 | +3.4% | **+5.0%** | 47.4% |
| t2 | 9,089 | −0.012 | −0.055 | −5.6% | **−39.8%** | 33.8% |
| t3 | 16,108 | −0.002 | −0.042 | −3.9% | **−28.5%** | 38.4% |
| t4 | 22,353 | −0.004 | −0.035 | −4.2% | **−26.0%** | 38.7% |

(t1 reproduces the published US leg: ρ≈+0.04, hit 47–48% ✓.)

**(b) Book-rule analog** — `vi-paper-replay.py` (live selection rule:
absolute score ≥60 AND px ≤ 0.77×IV, all gate-passers when ≥5 else
top-quintile of eligible; EW; quarterly; US cost 0.10–0.15% RT):

| tier | cost RT | book ret | EW bench | **excess** | CAGR | maxDD | rule mix (gate dates) |
|---|---|---|---|---|---|---|---|
| t1 | 0.15% | +136.1% | +109.1% | **+27.0pp** | +22.4% | −20.6% | gate 10/18, quintile 8/18 |
| t2 | 0.15% | +139.6% | +134.9% | **+4.7pp** | +22.9% | −5.5% | gate 18/18 |
| t3 | 0.15% | +160.1% | +120.5% | **+39.6pp** | +25.3% | −5.0% | gate 18/18 |
| t4 | 0.15% | +149.4% | +122.2% | **+27.2pp** | +24.0% | −5.4% | gate 18/18 |

(0.10% RT column in the JSON: +27.7/+5.4/+40.3/+28.0pp — the verdict
is cost-insensitive at US cost levels.) t1 at 0.4% TH-cost convention
reproduces the published replay (+23.4pp) ✓.

**Score distribution & gate pass rates** — `vi-us-score.py` (EDGAR
fundamentals + Yahoo fills + sector overrides) on the widest tier,
sliced per tier (absolute scores are per-name; slicing is exact):

| tier | requested | scored | excl (REIT) | err | degenerate | gate-eligible | gate rate | mean score |
|---|---|---|---|---|---|---|---|---|
| t1 | 89 | 81 | 8 | 0 | 11 | 1 | 1.2% | 60.3 |
| t2 | 521 | 491 | 30 | 0 | 70 | 14 | 2.9% | 58.8 |
| t3 | 920 | 857 | 62 | 1 | 113 | 34 | 4.0% | 58.7 |
| t4 | 1,276 | 1,189 | 85 | 2 | 158 | 50 | 4.2% | 57.5 |

Historical gate intensity (replay, mean per score date): t1 4.1
gated (fell back to quintile 8/18 dates), t2 23.1, t3 47.8, t4 78.7
gate-eligible names — wider universes pass the *absolute* gate more
often because more cheap/cyclical names exist, even as the *rank*
signal degrades.

Degenerate-flag rate ≈13% of scored names at every tier (vs "16/85"
noted 2026-10-14 on the overlap — consistent once the wider, messier
filers are included).

## 3. Bias bound (task 3)

Defined per card: `edge(t1) − edge(t4)`.

| instrument | edge t1 | edge t4 | bound (t1−t4) |
|---|---|---|---|
| Book excess @0.15% RT | +27.0pp | +27.2pp | **−0.2pp ≈ 0** |
| Rank Q5−Q1 12m | +5.0% | −26.0% | **+31.0pp** |

Reading:

- On the **book rule**, widening changes nothing material — the
  positive excess is not an artifact of the 89-name list. But it is
  also not monotone (+4.7 → +39.6 → +27.2pp across t2→t4): the
  "edge" is whichever cyclicals/value names each tier happens to
  contain in 2022–2026, i.e. **factor timing, not scorer skill**.
  Selection sector mix (t4, name-quarters): Consumer Cyclical 332,
  Financial Services 314, Energy 243, Basic Materials 180 of ~1,770 —
  the gate book is a diversified cyclicals/value fund.
- On the **rank score**, the t1 result was entirely composition:
  ρ turns negative the moment the rest of the S&P 500 enters (t2),
  and stays negative through t4. There is no survivorship "bound" to
  compute — the honest bound is that the published +0.04ρ/+5%spread
  was a ~89-name artifact and the wide-universe truth is ≈0 to
  negative.

**Recommendation (per card):** keep the US sleeve **mark-only**
(current design — `vi-us-paper.py` shadow accumulates forward
evidence at zero cost). Do not retire `vi-us-score.py` outright — it
still feeds the shadow book and the absolute-gate experiment — but
**retire the US rank-score path as a selection signal**: it is
falsified at every wider tier. If a future card revisits US
promotion, the gate+MOS book (not the rank composite) is the only
candidate worth forward-testing, and only after the shadow book has
≥2–3 quarters of live marks.

## 4. Score-degradation audit (task 4)

Question: do `vi-score.py`'s absolute thresholds (score ≥60, px ≤
0.77×IV) and `vi-backtest.py`'s rank-top-quintile semantics select the
same book on the same date?

Method: per tier×score-date, rebuilt the absolute Phase-0 score for
every obs row through `vi-paper-replay.build_m`/`score_obs` (the same
path the replay uses), applied the live gate rule, and compared the
picked set to the top-quintile of the obs rank composite
(`vi-us-universe-bound.py::audit_semantics`).

| tier | dates with identical books | mean Jaccard | mean \|abs-only\| | mean \|rank-only\| | fwd3 abs−rank | fwd3 abs−bench | fwd3 rank−bench |
|---|---|---|---|---|---|---|---|
| t1 | 0/18 | 0.23 | 5.6 | 12.3 | +0.33%/qtr | +1.44%/qtr | +1.11%/qtr |
| t2 | 0/18 | 0.13 | 8.8 | 87.2 | +1.08%/qtr | +0.26%/qtr | −0.83%/qtr |
| t3 | 0/18 | 0.15 | 18.7 | 150.1 | +1.60%/qtr | +1.11%/qtr | −0.49%/qtr |
| t4 | 0/18 | 0.17 | 31.2 | 201.3 | +1.50%/qtr | +0.78%/qtr | −0.72%/qtr |

Findings:

- **The two semantics NEVER select the same book** — 0/18 identical
  dates in every tier; mean overlap (Jaccard) 0.13–0.23. Any claim
  comparing "the VI score" across the live gate and the backtest rank
  path is comparing different portfolios.
- The absolute gate picks a *small, deep-value* set (gate-passers,
  ~5–79 names); rank-top-quintile picks ~20% of the universe
  (~250 names at t4). Set sizes differ by construction — the
  |rank-only| column is large partly for that reason.
- Economically they diverge: the absolute-gate book beats its bench
  next-quarter in all tiers (+0.3 to +1.4%/qtr); the rank-quintile
  book *underperforms* its bench in t2–t4 (−0.5 to −0.8%/qtr). The
  absolute score's MOS leg (px ≤ 0.77×IV) is doing the work — it is
  effectively a value screen the rank composite lacks.
- Consequence for the program: `vi-backtest` rank stats and
  `vi-paper`/`vi-us-paper` gate books answer different questions.
  Cross-referencing them (e.g. "backtest says no edge, gate book says
  +27pp") is not a contradiction — it is two different selection
  rules. Future edge claims must name the semantics.

## 5. AUD-2539 coordination (task 5)

`edge-exhaust-vi-score-pit-audit` (AUD-2539) landed concurrently:
`vi-score-pit-audit-2026-12-15.md`. Its findings referenced, not
duplicated:

- **EDGAR fundamentals are keyed on SEC `filed` dates — verified
  clean** for the `vi-us-score.py` path used here (current-snapshot
  run; `--asof` PIT mode was *not* used — it is contaminated per the
  audit: price + Yahoo fill stay "today").
- **The backtest/replay obs do NOT use EDGAR** — they come from Yahoo
  fundamentals-timeseries with the repo's 150d publication-lag
  convention. The audit's TH finding (asOfDate=period-end is
  lookahead-prone; ≥120d lag required for annuals) applies equally
  here and is satisfied: US 10-K deadline is 60–90d, so 150d is
  conservative. Residuals shared with TH: Yahoo serves
  as-currently-reported (restated) values; US obs have no owner
  fields (current-snapshot insider% is TH-only) → owner component
  runs on PIT dividend metrics only — already disclosed in the
  replay.
- Universe-membership survivorship (this card) is orthogonal to the
  audit's lookahead findings; both are documented biases, neither
  rescued by the other.

## 6. Caveats & residuals

- **Survivorship is bounded, not eliminated.** All tiers are current
  members; delisted losers are absent everywhere. The t1→t4 spread
  measures *breadth* sensitivity, not true PIT edge. Paid PIT
  membership (Sharadar/SP) remains the documented residual.
- **Overlapping windows**: quarterly 3m forward returns overlap ~4×;
  per-date t-stats are optimistic (same caveat as vi-backtest).
- **Replay approximations** (from `vi-paper-replay.py` docstring):
  owner fields current-snapshot/absent for US; `fwd_3` ≈ quarter
  return; sparse names absent from obs (selection bias vs live
  top-N); final-period cost charged with no return (conservative).
- **Book excess ≠ skill**: the gate book is a cyclicals/value factor
  portfolio; its +27pp is in-sample factor timing in a market that
  rewarded cyclicals 2022–2026. Forward shadow-book marks are the
  only honest test.
- Yahoo throttling during the parallel score run caused 185 transient
  "no daily bars" errors; all were re-run serially and resolved
  (2 permanent EDGAR errors remain: unmapped/guard-failed tickers).

## 7. Reproduction

```
python3 scripts/vi-us-universe-tiers.py --workers 8     # tiers + $vol screen
python3 scripts/vi-backtest.py --no-th --no-layer2 \
    --us-file <dir>/tier-tN.json --out-prefix vi-backtest-us-tN \
    --reports-dir <dir>                               # per tier (t4 first)
python3 scripts/vi-us-score.py --symbols-file <dir>/tier-t4.json \
    --json <dir>/vi-us-scores-t4-<date>.json --md <dir>/vi-us-scores-t4-<date>.md
python3 scripts/vi-paper-replay.py --backtest <dir>/vi-backtest-us-tN-<date>.json \
    --region US --cost-rt 0.0015 --out-prefix vi-us-replay-tN-c15 \
    --reports-dir <dir>                               # ×4 tiers ×{0.001,0.0015}
python3 scripts/vi-us-universe-bound.py --dir <dir>    # this report's JSON+MD
```

New/changed code: `scripts/vi-us-universe-tiers.py` (new),
`scripts/vi-us-universe-bound.py` (new), `--us-file/--us-tier/
--no-th/--reports-dir` in `vi-backtest.py`, `--symbols-file/--tier`
in `vi-us-score.py`, `--cost-rt` in `vi-paper-replay.py`.
