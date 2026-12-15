# Ordinal-grammar screen — edge-exhaust-signal-geometry (2026-12-15)

Card `signal-geom-ordinal-grammar` (OPS-2578). Question: do frequent
SAX-style n-gram "market vocabulary" states predict forward returns or
realized vol beyond the unconditional mean — i.e. is there a
nonparametric ordinal grammar worth carrying as regime states, and
does it add anything the MED-2575 entropy screen
(`determinism-screen-2026-12-15.md`) did not already find?

Reproduce:

```bash
experiments/gold-thb-usd-causality/.venv/bin/python \
  experiments/trading-strategy-eval/ordinal_grammar.py \
  --data ~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/data \
  --out docs/reports/edge-exhaust
```

Companions: `ordinal-grammar-2026-12-15.json` (all 4,809 cells),
`ordinal-grammar-grid-2026-12-15.csv.gz` (same, tabular),
`ordinal-grammar-grammar-2026-12-15.json` (learned top-pattern →
next-letter distributions), `ordinal-grammar-summary-2026-12-15.json`.

## Method

- **Letters**: daily log return z-scored against its own trailing
  252-day mean/std (shifted one day — causal), then binned into
  equal-probability Gaussian buckets, alphabet a ∈ {3,4,5}. Letter 0 is
  always the lowest-return bucket, a−1 the highest; for a=3 the cuts
  are z = ±0.674, so letter 1 = the middle ~50% of days.
- **Patterns**: n-grams n ∈ {3,4,5} over the letter sequence; pattern
  strings are written oldest→newest (rightmost letter = most recent
  day). A pattern "ends" on day t if the last n letters match.
- **Universe**: `set` (^SET.BK, 2000→, 6,572 return days), `mai`
  (MAI index, 2002→, 5,909), `dxy` (DXY, 2010→, 4,025), `xau_thb`
  (xau_usd×usd_thb×0.4729 bar, 2014-11→, 3,154).
- **Targets**: forward 1/5/20d log returns; `rv20` = realized vol =
  std of the next 20 daily log returns.
- **Test**: per-pattern OLS `y ~ 1 + I(pattern_end)` with Newey-West
  HAC (lag = horizon) — beta is the pattern's excess vs the
  unconditional mean. This is the single-series analog of
  `clustered_edge`: `daily_collapsed_edge` degenerates on
  one-observation-per-day panels (same note as the determinism screen);
  the NW lag is what covers the overlapping forward windows.
- **Frequency gate**: pattern count ≥ 30 and ≥ 30 non-pattern days.
- **Multiple testing**: BH-FDR at q = 0.05 applied (a) within each
  (asset × a × n × target) family and (b) **pooled across all (a,n)
  per (asset × target)** — the stricter read of "pattern count is
  large". **Holdout**: sign(beta) must agree on a first-70% /
  last-30% day-order split, each half independently clearing the
  count gate.
- **Grammar**: for every (asset, a, n) the 10 most frequent patterns
  with their empirical P(next letter | pattern) — the Markov half of
  the card.

4,809 pattern×target cells screened. (A first pass at ~21:05 dropped
the rv20 leg to a loop bug and double-counted ret20; this run is the
corrected, authoritative grid.)

## Screen totals (pooled-BH / pooled-BH-and-holdout-consistent)

| asset\|target | cells | fam-FDR | fam+cons | pooled | pooled+cons | best \|t\| |
|---|---|---|---|---|---|---|
| set\|ret1  | 420 | 2  | 0  | 1  | 0  | 4.14 |
| set\|ret5  | 419 | 1  | 0  | 0  | 0  | 3.19 |
| set\|ret20 | 419 | 4  | 1  | 0  | 0  | 3.47 |
| set\|rv20  | 419 | 119| 36 | 114| 37 | 6.55 |
| mai\|ret1  | 379 | 24 | 8  | 24 | 8  | 4.62 |
| mai\|ret5  | 379 | 30 | 11 | 26 | 8  | 4.60 |
| mai\|ret20 | 376 | 19 | 10 | 21 | 8  | 5.37 |
| mai\|rv20  | 376 | 110| 31 | 112| 31 | 7.44 |
| dxy\|ret1  | 235 | 0  | 0  | 0  | 0  | 2.74 |
| dxy\|ret5  | 235 | 1  | 0  | 0  | 0  | 2.84 |
| dxy\|ret20 | 234 | 0  | 0  | 0  | 0  | 3.31 |
| dxy\|rv20  | 234 | 31 | 5  | 31 | 5  | 4.86 |
| xau_thb\|ret1  | 172 | 1 | 0 | 0 | 0 | 3.14 |
| xau_thb\|ret5  | 172 | 2 | 0 | 0 | 0 | 3.31 |
| xau_thb\|ret20 | 170 | 1 | 0 | 0 | 0 | 3.18 |
| xau_thb\|rv20  | 170 | 5 | 0 | 5 | 0 | 3.88 |

## Finding 1 — the vol leg is the real signal (vol clustering, ordinal form)

Forward-20d realized vol is strongly pattern-dependent on SET, MAI and
DXY; XAU-THB produces nothing that survives the holdout.

The structure is symmetric and interpretable:

- **Quiet patterns → lower forward vol.** Long runs of middle letters
  (recent days all near their trailing median) predict *below-average*
  next-20d vol, surviving pooled FDR + holdout on all three assets.
  Largest cells:

  | asset | pattern (a,n) | beta (abs) | rel. to mean rv20 | t | count |
  |---|---|---|---|---|---|
  | set | `111` (3,3)   | −0.00260 | −25% of 0.0104 | −6.6 | 514 |
  | set | `1111` (3,4)  | −0.00281 | −27% | −5.7 | 267 |
  | set | `11111` (3,5) | −0.00339 | −33% | −5.4 | 138 |
  | mai | `1112` (3,4)  | −0.00210 | −20% of 0.0104 | −6.2 | 182 |
  | mai | `111` (3,3)   | −0.00176 | −17% | −5.1 | 584 |
  | dxy | `110` (3,3)   | −0.00042 | −10% of 0.0040 | −4.4 | 159 |

- **Whipsaw / streak-break patterns → higher forward vol.** Alternating
  extremes and fresh down-streaks predict *above-average* vol:
  set `020` (low→high→low) +0.0033 (+32%), `200`/`002` ~+0.002;
  mai `000` +0.0024, `001`/`002`/`100` positive; dxy has no
  high-vol survivors — its vol is simply less patternable.

This is GARCH-style vol clustering expressed in the ordinal grammar:
three middling days *mean* small |z| returns, which mechanically
implies low recent vol, which clusters forward. The value is not new
information — it is a **vocabulary**: "111…" and "020/200/002" are
readable regime labels that a downstream gate can use without
recomputing vol windows. Cross-check vs the determinism screen: `det`
was also a vol feature with asset-flipping sign; the ordinal quiet
patterns agree in sign on SET/MAI (low-state → low vol) — consistent,
not contradictory.

## Finding 2 — returns: only MAI, and it is asymmetric

No return cell survives pooled FDR + holdout on SET, DXY or XAU-THB
(the single SET `221`-family ret20 survivor is family-FDR only and its
OOS beta is ~10× weaker than IS — fragile). MAI is the exception, at
every horizon, and the edge is **downside-skewed**:

| target | pattern (a,n) | beta | t | count | IS / OOS beta |
|---|---|---|---|---|---|
| ret1  | `011` (3,3) | −0.267% | −3.9 | 281 | −0.25 / −0.28 |
| ret1  | `221` (3,3) | +0.267% | +4.1 | 211 | +0.21 / +0.41 |
| ret5  | `011` (3,3) | −0.727% | −4.6 | 281 | −0.81 / −0.50 |
| ret5  | `100` (3,3) | −1.088% | −3.8 | 165 | −1.20 / −0.80 |
| ret5  | `221` (3,3) | +0.655% | +3.8 | 211 | +0.65 / +0.63 |
| ret20 | `100` (3,3) | −2.856% | −5.4 | 163 | −2.93 / −2.59 |
| ret20 | `011` (3,3) | −1.782% | −4.3 | 278 | −1.89 / −1.43 |
| ret20 | `001` (3,3) | −2.022% | −3.7 | 228 | −2.20 / −1.55 |
| ret20 | `020` (3,3) | −2.341% | −3.7 | 119 | −2.15 / −2.65 |

Reading (letters oldest→newest; 0 = bottom-quartile z-day, 2 =
top-quartile): patterns *ending* in low letters after a mid/high
start — `100`, `010`, `011`, `001`, `020`, `110` — predict MAI
underperformance out to 20d (−1.4% to −2.9% vs a +0.27% unconditional
20d mean, on a 7.5% 20d sigma ≈ 0.2–0.4σ per event). Patterns ending
high (`221`, `211`, `212`, `222`) predict *next-day/next-week*
outperformance (+0.2–0.27%/d, +0.5–0.66%/5d) but their 20d edge does
not survive — the MAI grammar is a short-horizon momentum signal on
the upside and a longer-horizon downdraft signal on the downside.

Robustness: the `100` 20d edge is negative in 19 of 24 calendar years
(only 2003/2007/2009/2021 positive) — broad-based, not one regime.
Event counts are modest (119–281 over ~24y), so per-pattern betas are
noisy even when the sign is stable; treat magnitudes as indicative.

## Finding 3 — the letter-level Markov chain is nearly flat

P(next letter | top pattern) tops out around 0.4–0.56 (e.g. SET
`111`→`1`:0.52, `2`:0.27, `0`:0.21; MAI `011`→`0`:0.39,
`1`:0.38,`2`:0.23). Day-to-day letter transitions carry almost no
information — consistent with daily returns being close to a random
walk at the 1-day ordinal level. All the predictive content lives in
3+-day paths (Finding 2) and in vol-state persistence (Finding 1).
Full successor tables: `ordinal-grammar-grammar-2026-12-15.json`.

## Verdicts

- **rv20 ordinal states — PASS as a vol-regime vocabulary** on SET,
  MAI, DXY (37/31/5 pooled+consistent cells respectively, |t| up to
  7.4). Not a new information source — it re-expresses vol clustering —
  but it is cheap, readable, and FDR-clean. Candidate input to the
  same regime-gate slot `det`/`mtf_score` occupy; worth one combined
  check (does `111`-state add anything *conditional on* trailing
  realized vol?) before promoting.
- **MAI downside-ordinal patterns (`100`,`011`,`001`,`020`,`010`,
  `110`) — PASS-leaning return signal**, the only return result in the
  screen: pooled-FDR + holdout-consistent at 1/5/20d, sign-stable
  across 19/24 years. Magnitude ~0.3–2.9% per event is tradeable-sized
  for a weekly-rebalanced book but events are sparse; next step would
  be a proper event-study with costs, not promotion.
- **SET/DXY/XAU-THB returns — FAIL.** Nothing survives pooled FDR +
  holdout; best raw |t| ≈ 3.3–4.1 is what you'd expect from ~200–400
  cells of noise.
- **XAU-THB rv20 — FAIL.** 5 family-FDR cells, zero consistent; the
  2014-11→ sample is also the shortest, so power is lowest there.
- **Letter-level Markov — FAIL as a predictor** (flat successor
  distributions); the grammar only earns its keep at n ≥ 3 paths.

## Caveats

- ~4,809 cells screened; even with pooled BH + holdout, expect a
  handful of residual false positives — the PASS calls rest on
  cross-horizon/cross-asset consistency of the *structure* (quiet→low
  vol, whipsaw→high vol, MAI-down-ordinal→underperformance), not on
  any single cell.
- p-values are normal-approximation from NW-HAC z-stats; with
  overlapping 20d windows effective n is well below the row count —
  the holdout split is the main guard against that.
- Letter buckets are trailing-252d z-scores, so "quiet" patterns are
  partly mechanical low-vol states (see Finding 1); the return-leg
  results are *not* mechanical in the same way — a mid/low letter
  encodes sign+magnitude of the daily move, not its vol.
- `xau_thb` history starts 2014-11 (3,154 days) — shortest sample,
  fewest candidate patterns (170–172 cells/target vs ~400 for SET).
- Pattern strings keep leading zeros (`011` ≠ `11`); the grid CSV
  stores them as text.
