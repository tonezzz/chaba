# USD/THB LLM news-sentiment backfill — validation verdict (2026-12-31 run, assessed 2027-01-02)

Card `colab-pack-llm-scored-thb-set-news-senti-6ef514` steps 3-4
(ref OPS-2742; remainder dispatch 20270102-131405; prior context:
`usd-thb-sentiment-wiring-weakpoints-2026-12-19.md`,
`docs/ssot/jobs/lab/2026-12-31-thb-news-sentiment-llm-rss-backfill.yml`).

## Step 3 — full backfill: DONE

Pack `thb-news-sentiment-llm-v2` ran to completion on the Colab T4
lane (Drive `ada-nest/packs/thb-news-sentiment-llm-v2/done` +
`out/`):

- **2008/2008 articles scored, 0 failures**, 738 covered days,
  2024-01-01 -> 2026-12-31. Wall **669.6s** on Tesla T4,
  Qwen/Qwen3-8B @ `b968826`, verdict `pass`
  (`out/metrics.json`, `out/verdict.json`).
- Article scores are ternary {-1, 0, +1}: 573 bearish / 1104 neutral /
  331 bullish. Daily `score` = per-day mean of article scores —
  schema-compatible with `news_sentiment_thb.csv`
  (`date,score,n_headlines`; + = baht bullish = USD/THB down).
- Coverage by year: 2024 = 211 days / 379 articles, 2025 = 240 / 565,
  2026 = 287 / 1064 (RSS recall thins in early 2024 — 358 zero-article
  days corpus-wide).

## Step 4 — validation vs USD/THB

Method: `experiments/gold-thb-usd-causality/research/
usdthb_sentiment_llm_eval.py` — same zigzag (2%), `sent_mean`/
`sent_delta`, `div_flag`, lagged-corr math as
`usdthb_sentiment_legs.py`, applied to the LLM series as its own
construct (never mixed). Inputs: `usd_thb.csv` +
`news_sentiment_thb_llm.csv` (the v2 `daily_sentiment_thb.csv`
renamed) in the canonical experiment data dir.

### Daily corr vs USD/THB log returns (n≈790 trading-day overlap)

| construct | lag -2 | lag -1 | lag 0 | lag +1 | lag +2 |
|---|---|---|---|---|---|
| **LLM v2** (ffill) | +0.011 | -0.094 | **-0.105** | -0.044 | +0.062 |
| LLM v2 (fresh ≤5d) | +0.011 | -0.096 | **-0.110** | -0.048 | +0.059 |
| GDELT hist (context-only) | -0.027 | -0.026 | -0.016 | -0.006 | -0.020 |

- Sign convention holds: sentiment+ = baht bull = USD/THB **down**,
  so the expected corr is negative — the LLM construct delivers it.
- Same-day **-0.105** (n=791-795) is ~6.5x the GDELT hist magnitude
  and statistically significant (t≈-3.0, p≈0.003), but explains only
  ~1.1% of daily-return variance — real, small.
- **Lag asymmetry is the honest caveat**: |corr(ret_t, sent_{t+1})|
  (-0.094) exceeds |corr(ret_t, sent_{t-1})| (-0.044) — news follows
  price at least as much as it precedes it. This is a coincident /
  nowcast construct, not a standalone predictor.

### Per-leg table (22 zigzag legs since 2024-01-01, 2% threshold)

| construct | aligned (news opposes USD/THB move) | DIV (news same direction) | no signal |
|---|---|---|---|
| **LLM v2** | **13/20 = 65%** | 7 | 2 legs (zero-article windows) |
| GDELT hist | 11/22 = 50% | 11 | 0 |
| live lexicon | 1 leg overlaps (immaterial, n=18d) | | |

LLM `sent_mean` per leg ranges -0.47..+0.27 (sd 0.52-0.61 across
regimes) vs GDELT's ±0.05 hover — the LLM series has real dynamic
range where GDELT was noise. 7 DIVs cluster on USD/THB-down legs
(baht-strengthening moves) where Thai daily-fix news stayed
bearish-leaning — worth a look but not disqualifying at n=20.

### Construct independence

corr(LLM, GDELT hist) = **-0.058** on 705 shared days — the LLM
series is essentially orthogonal to the GDELT tone construct, i.e.
it carries information the old construct did not. corr(LLM, live
lexicon) = -0.252 on n=18 — noise, live series too young.

## Verdict

**Beats context-only on the declared metric**: same-day corr
-0.105 vs ~0 (p≈0.003, correct sign, ~6.5x magnitude) and 65% vs 50%
leg-direction agreement. But the edge is modest and coincident-
weighted — this is a usable *context/nowcast* construct, not a
predictive signal.

Step-5 proposal (decision reserved for Tony — board request raised on
the spec-gap card): adopt as a **third construct** — land
`news_sentiment_thb_llm.csv` in the canonical experiment data dir and
keep `usdthb_sentiment_llm_eval.py` as the repeatable eval. Do NOT
wire it as the live scorer: the live slot already belongs to the
gemini-2.5-flash-lite construct accumulating in
`news_sentiment_thb.csv` (OPS-2827), and this Colab path is a batch
backfill lane, not a daily collector.

## Reproduce

```bash
# pull pack outputs
rclone copy gdrive:ada-nest/packs/thb-news-sentiment-llm-v2/out/ /tmp/thb-v2-out/
# stage data dir: usd_thb.csv + news_sentiment_thb{,_hist,_llm}.csv
#   (news_sentiment_thb_llm.csv = out/daily_sentiment_thb.csv renamed)
cd experiments/gold-thb-usd-causality
uv run --with pandas --with numpy python \
    research/usdthb_sentiment_llm_eval.py --data /path/to/data --since 2024-01-01
# baseline constructs for comparison:
uv run --with pandas --with numpy python \
    research/usdthb_sentiment_legs.py --data /path/to/data --since 2024-01-01
```

Full eval stdout: captured in the dispatch worktree run of
2027-01-02 (llm-eval.txt); headline numbers above.
