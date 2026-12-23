# News-window event study — does aggregated chatter predict CARs?

**Date:** 2026-12-16 · **Card:** lab-event-news-window-study
**Trigger:** Tony directive — build on `news_event_feeds.py` candidates pool
(4,636 items and growing), `news_event_study.py` CARs, `news_sentiment.py`
lexicon scorer. Design: match candidates to catalog/class events in
pre/post windows, aggregate chatter metrics, test 4 falsifiable hypotheses
vs CARs + placebo, report whether chatter adds predictive power over CARs
alone.

## TL;DR

- **Pipeline built and run end-to-end.** `research/event_news_study.py`
  matches the live candidates pool (7,422 url-deduped records, pulled from
  board-api `/news-candidates` on idc03 — the pool is gitignored and
  live-only) against 192 catalog/class events, writes
  `data/event_news_links.jsonl` (538 links) + per-event window aggregates +
  CARs, and scores hypotheses a–d against a non-event-date placebo.
- **Done-when met on count, thin on power: 16 events scored** (≥10
  required), 11 with ≥8 matches. **Verdict: NULL — no measurable
  predictive power at current coverage.** Every correlation is
  non-significant; event |CAR| does not beat the placebo distribution
  (real 0.974% vs plac 0.948%, bootstrap p=0.81).
- **The binding constraint is pool age, not methodology.** Candidates are
  dense only since ~2026-10 (30–90 items/weekday), ramping to 100–800/day
  since 2026-12-08. Events before ~Sep-2026 have effectively zero
  pre-window coverage; the 16 matched events are almost all Oct–Dec-2026
  FOMC / BOT-MPC / SET-review / Motor-Expo. Correlations at n=16 cannot
  resolve the effect sizes hypothesized — this is an *underpowered null*,
  and the honest reading is "re-run as the pool ages," not "chatter is
  proven useless."
- **One caveat that must travel with any future positive result:** the
  pre_n placebo "win" (real 7.5 vs plac 0.04 items, p=0) is **tautological**
  — the matcher requires event-specific terms, so matched chatter
  concentrates near event dates by construction. The informative placebo
  comparisons are the CAR-side ones, and those are null.

## Method

Script: `experiments/fdi-sector-impact/research/event_news_study.py`
(stdlib + pandas/numpy/scipy via the lane `.venv`; run
`.venv/bin/python research/event_news_study.py --placebo 25 --boot 1000`).

**Events (192 loaded).** Union of `catalog/news_events_{th,us}.jsonl`
(promoted candidates), `catalog/events_{th,us}.jsonl` (FDI catalog), and
`research/event_classes.yml` `dates:` archives (bot_mpc, set_index_review,
motor_show, fomc, boi_approval, fdi_*). Each event resolves to market,
t0 (first trading day ≥ event date), basket set, sentiment domain
(`set` lexicon for TH, `us_eq` for US), and expected direction where
known.

**Candidates (7,422 after URL dedupe, keep-earliest).** Pulled via
`GET /news-candidates?state=all` from board-api on idc03 into the
worktree's gitignored `data/news_candidates.jsonl`. `pub` is RFC-822;
`fetched_at` used for detection-lag disclosure only. Candidates are
indexed to trading days per market bench (TH siamchart 12,651 rows;
US Yahoo 3,005 rows + SET50 single-ticker panel augmentation).

**Matching.** Score ≥3 (`MATCH_MIN`) from: sector_tags ∩
candidate `tags_hint`; `ticker_hint`/feed-name → basket reverse-map via
`sector_map.yml`; entity/company-name regex; EN+TH keyword overlap.
Each link records `{event_id, candidate_id, window, offset, score,
matched_terms}`. Windows: pre = trading days [t0−10, t0−1], post =
[t0, t0+10]; matches outside are labeled `early`/`late` and kept in the
links file but excluded from aggregates.

**Aggregates per event × window.** n_items (url-deduped), unique sources,
mean lexicon sentiment (`news_sentiment.py` BULL/BEAR_EN + BULL/BEAR_TH
phrase lists per domain), sentiment slope vs offset, first-seen lead in
trading days, max items/day burst, detection lag (fetched_at − pub).

**CARs.** `event_study.py` market-model engine (estimation [−60,−11],
min 30 obs): m5_0, d0, p5, p20, p63, m5p20, m5p63, m5p126 per basket;
event CAR = mean across baskets. Sign-hit scored only where
`expected_dir`/`dir_map` is known.

**Hypotheses (falsifiable).**
a. pre-window volume/sentiment ~ |CAR_m5_0| and sign-hit (crowd anticipates)
b. post-window sentiment drift ~ p5/p20 CAR continuation (news momentum)
c. rumor intensity ≫ event-day spike ~ informed positioning (OPS-2617
   BOI-calm link)
d. placebo: same windows on non-event trading days (25 random t0s per
   event, ±15 td exclusion around any real event; 400 placebo rows;
   bootstrap B=1000)

## Coverage disclosure (read first)

| pool fact | value |
|---|---|
| records (url-deduped) | 7,422 (7,423 raw) |
| by market | th 5,614 / us 1,809 |
| bulk year | 2026: 7,138 records; all other years: 284 stragglers (theme feeds carry old articles; earliest pub 2011) |
| months ≥100 items | 2026-04 → 2026-12 only |
| dense daily rate | ~30–90 items/weekday since ~2026-10-01; 100–824/day since 2026-12-08 |
| events loaded / matched / scored | 192 / 16 / 16 (11 with ≥8 matches) |

Events before ~Sep-2026 have no usable pre-window coverage — the pool
simply did not exist. The matched set is therefore selected on *coverage*,
not on outcome: 7× fomc (2026-03→12), 5× bot_mpc (2021→10, mostly
stragglers), 3× set_index_review, 1× motor_show news-catalog event.
US coverage is thinner still (1,809 items) and fomc-dominated.

## Results — per-event table (16 scored events)

CARs are mean-across-baskets market-model CARs. `pre_n`/`post_n`/
`day0_n` = matched items in [t0−10,t0−1] / [t0,t0+10] / t0.
`car_p20` NaN where the post window exceeds price data (events ≤~20 td
before data end).

| event | mkt | date | cls | match | pre_n | src | pre_sent | day0_n | post_n | CAR m5_0 | CAR p20 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| th-news-20261214-motor-expo-2026 | th | 2026-12-14 | motor_show | 108 | 17 | 9 | 0.000 | 60 | 91 | +1.31% | — |
| bot_mpc:2021-06-23 | th | 2021-06-23 | bot_mpc | 1 | 1 | 1 | 0.000 | 0 | 0 | −0.92% | −0.91% |
| bot_mpc:2026-04-29 | th | 2026-04-29 | bot_mpc | 1 | 1 | 1 | +1.000 | 0 | 0 | −0.09% | +3.19% |
| bot_mpc:2026-06-24 | th | 2026-06-24 | bot_mpc | 1 | 0 | 0 | — | 0 | 1 | +1.58% | +6.27% |
| bot_mpc:2026-08-26 | th | 2026-08-26 | bot_mpc | 9 | 3 | 3 | −0.333 | 0 | 1 | +0.10% | −7.26% |
| bot_mpc:2026-10-28 | th | 2026-10-28 | bot_mpc | 15 | 5 | 4 | −0.200 | 2 | 3 | +1.60% | +3.96% |
| set_index_review:2022-06-20 | th | 2022-06-20 | set_index_review | 1 | 0 | 0 | — | 0 | 1 | +0.15% | +1.28% |
| set_index_review:2026-06-17 | th | 2026-06-17 | set_index_review | 9 | 2 | 1 | +0.500 | 0 | 5 | +0.98% | +2.68% |
| set_index_review:2026-12-15 | th | 2026-12-15 | set_index_review | 57 | 26 | 9 | −0.038 | 13 | 13 | +0.07% | — |
| fomc:2026-03-18 | us | 2026-03-18 | fomc | 5 | 2 | 1 | 0.000 | 0 | 2 | +0.23% | −0.94% |
| fomc:2026-04-29 | us | 2026-04-29 | fomc | 14 | 2 | 2 | 0.000 | 0 | 1 | −0.36% | −6.21% |
| fomc:2026-06-17 | us | 2026-06-17 | fomc | 16 | 2 | 2 | −0.500 | 1 | 4 | +2.31% | +4.26% |
| fomc:2026-07-29 | us | 2026-07-29 | fomc | 31 | 9 | 8 | +0.222 | 3 | 12 | +0.17% | −2.95% |
| fomc:2026-09-16 | us | 2026-09-16 | fomc | 41 | 4 | 3 | 0.000 | 6 | 19 | −3.77% | −1.66% |
| fomc:2026-10-28 | us | 2026-10-28 | fomc | 69 | 15 | 11 | +0.133 | 7 | 20 | +1.61% | +7.75% |
| fomc:2026-12-09 | us | 2026-12-09 | fomc | 160 | 31 | 24 | −0.032 | 40 | 87 | −0.36% | — |

Match-quality sanity checks (spot-read of `event_news_links.jsonl`):
fomc:2026-12-09 pre-window items are genuine Fed/rate-decision headlines
(24 unique sources); motor-expo pre/post items are booking/coverage
stories; set_index_review:2026-12-15 pre items are SET50/SET100 review
speculation. Old-date events (bot_mpc:2021, set_index_review:2022) have
1–2 matches — straggler articles, treat as noise rows.

## Hypothesis verdicts

### a. Pre-window rumor volume/sentiment ~ |CAR| / sign-hit — **NULL**

| test | n | spearman ρ | p |
|---|---|---|---|
| pre_n vs \|CAR_m5_0\| | 16 | +0.039 | 0.887 |
| pre_burst vs \|CAR_m5_0\| | 16 | −0.020 | 0.940 |
| pre_sent vs CAR_m5_0 | 14 | −0.146 | 0.618 |
| pre_sent vs \|CAR_m5_0\| | 14 | −0.110 | 0.708 |
| pre_n vs sign_hit | 1 | — | underpowered |

Adequate-coverage subset (≥8 matches, n=11): pre_n vs |CAR| ρ=−0.303
p=0.365 — if anything the sign flips negative. **Crowd anticipation is
not visible in this pool at this n.**

### b. Post-window sentiment drift ~ p5/p20 continuation — **NULL (underpowered)**

| test | n | spearman ρ | p |
|---|---|---|---|
| (post_sent − pre_sent) vs CAR_p20 | 9 | +0.460 | 0.213 |
| drift vs CAR_p5 | 9 | +0.192 | 0.620 |
| post_sent_slope vs CAR_p20 | 5 | +0.718 | 0.172 |
| sign agreement (drift sign vs p20 sign) | 7 | 4/7 agree | binom p=1.0 |

Direction is consistently positive but n≤9 and p≥0.17 — cannot reject.
Forward windows are also truncated for the most recent events.

### c. Rumor intensity ≫ event-day spike = informed positioning — **NULL / confounded**

log(pre_n/day0_n) vs |CAR_m5_0|: ρ=−0.302, p=0.256 (n=16) — wrong sign for
the hypothesis. pre_n vs day0_n ρ=+0.890 (p≈4e-6) is **mechanical**: both
count items from the same news flow and both inflate with pool-coverage
recency — not evidence of informed positioning. rumor_led (pre_n > 2×
day0_n+1): n=2, mean |CAR| 0.13%; event_led: n=8, mean |CAR| 1.31% —
opposite direction, tiny n. The OPS-2617 BOI-calm comparison cannot be
tested here: boi_approval events are catalog-derived with 2020–2025
dates — zero pool coverage.

### d. Placebo control — **chatter concentrates (tautological); CARs don't beat placebo**

| metric | real mean | placebo mean | boot p | read |
|---|---|---|---|---|
| pre_n | 7.50 | 0.0375 | 0.000 | **tautology** — event-term matches cluster near event dates by construction; not evidence of signal |
| \|CAR_m5_0\| | 0.974% | 0.948% | 0.810 | events ≈ random dates on CAR magnitude |
| CAR_p20 | +0.728% | −0.049% | 0.368 | positive tilt, n.s. |
| pre_sent / post_sent | — | n_plac=1–2 | — | underpowered (placebo windows rarely contain matched items) |

87.5% of events have pre_n above their own placebo p90 — again the
matcher tautology, not anticipation. The CAR-side placebo is the honest
test and it says event windows here are **not** distinguishable from
random dates at n=16.

## Bottom line

**Does aggregated chatter add predictive power over CARs alone? No
measurable power at current coverage — verdict NULL (underpowered).**

What is proven: the plumbing works (match → link → aggregate → CAR →
placebo, all reproducible), match quality is good where coverage exists,
and the pool is growing ~30–800 items/day. What is not yet answerable:
whether pre-event chatter predicts returns — n=16 with coverage-selected
events cannot resolve it, and the CAR placebo already shows these events'
windows look like random dates.

**What would change the verdict:** re-run this script as the pool ages —
each passing week adds pre-window coverage for recent events and new
catalog events enter coverage. A positive result would need (i) n≳30
scored events, (ii) pre_n/|CAR| or drift/CAR correlations surviving
placebo comparison, (iii) the sign-hit test powered by events with known
direction. The `news-event-study` daily job on idc03 already refreshes
prices; wiring this script into a monthly re-run (or running it manually
each dispatch) keeps the question live at zero marginal cost.

**Feeds 'opportunity early':** not yet — no high-confidence pre-event
signal exists to trigger a watchlist. The honest precursor signal today
is *coverage*: an event only becomes testable once the pool spans its
pre-window, which the links file makes visible per event.

## Reproduce

```bash
cd experiments/fdi-sector-impact
# pool snapshot (gitignored data/): pull from board-api on idc03
#   GET /news-candidates?state=all&limit=500&offset=N -> data/news_candidates.jsonl
.venv/bin/python research/event_news_study.py --placebo 25 --boot 1000
# outputs: data/event_news_{links.jsonl,windows.csv,cars.csv,events.csv,
#          placebo.csv,placebo_detail.csv,study.json}
```

Multiple-testing note: ~20 correlation/placebo cells across hypotheses
a–d plus a 3-test adequate-subset robustness block; all reported p-values
are unadjusted — nothing survives even unadjusted, so FDR correction
cannot resurrect a signal here.
