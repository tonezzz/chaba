# GDELT backfill + event-news re-run — does real pre-window coverage change the verdict?

**Date:** 2026-12-18 · **Card:** lab-gdelt-news-backfill
**Follows:** `docs/reports/2026-12-16-event-news-window-study.md` (NULL at
n=16 scored, pool-age-limited)

## TL;DR

- **Backfill built and run.** `research/gdelt_event_backfill.py` queried
  the GDELT DOC 2.0 `artlist` API around all 251 study events (catalog +
  class archives), normalized hits into the `news_candidates.jsonl`
  schema, and merged **+9,246 unique candidates** into the pool
  (7,441 RSS → **16,687** total).
- **Coverage is real but partial.** GDELT's throttle is far harsher than
  documented (~1 request per several minutes per IP, fleet-wide, for
  hours). A 6-host parallel shard completed **25 of 251 plan units**
  (~10%), prioritized to the 40 narrow FDI/news catalog queries —
  ~15 catalog events now have dense ±16d GDELT coverage (Foxconn, GWM,
  TSMC, Samsung, Toyota, Hyundai, CATL, Honda-LG, Haier, Horizon+
  BEV, AWS Bangkok, DC-UKSG JV, SK Hynix, …).
- **Re-run result: scored events 16 → 46** (matched 21 → 60, links
  773 → 1,984). **Verdict stays NULL** — with real n the hypotheses do
  not survive. An intermediate run at n=29 showed a marginal
  "weak-positive" (one correlation at p=0.09); at n=46 it dissolved —
  textbook small-n artifact.
- **The placebo-concentration leg is tautological by construction**
  (see below) — do not read `d_placebo.pre_n` as evidence.

## What the backfill actually fetched

- Plan: `data/gdelt_plan.jsonl` — 251 fetch units (one per unique
  event×32-day-window query), rank-ordered cheap-narrow first:
  40 catalog/news, 57 macro (moc_trade), 154 class-archive
  (fomc/bot_mpc/set_index_review/motor_show).
- Execution: same script sharded `i/6` across tony-dell + idc03 + mn01
  + con01 + idc02 + tony-omen (6 independent IP rate buckets),
  `--interval 6`, 429 backoff to 360s, resumable raw cache under
  `data/gdelt_raw/` (72 JSON files collected back; bisect children
  included).
- Yield: ~25 top-level units touched; every saturated window bisected
  once (pre/post halves split at t0 — convenient for the study).
  Artlist cap = 250 records/call; `sort=dateAsc` so truncated leaves
  keep the earliest (deepest pre-window) articles.

## GDELT DOC 2.0 constraints discovered (corrects earlier notes)

1. **History works.** `artlist` + explicit `startdatetime`/
   `enddatetime` returns articles years back (verified 2017→2026).
   The "3-month" caveat applies to *wide* windows, not per-event
   ±16d spans.
2. **Query grammar is strict.** `(x)` single-term parens are rejected
   ("Parentheses may only be used around OR'd statements"); TWO
   AND'd OR-blocks `(a OR b) (c OR d)` ARE accepted (proven by
   successful fetches). Safe pattern used: `(terms…) sourcecountry:XX`.
   Wire domains (reuters/bloomberg) were dropped from the country
   clause to stay inside one OR-block — TH events rely on
   `sourcecountry:TH` (Thai outlets + TH-bureau wires).
3. **artlist records carry NO tone field** — sentiment stays with the
   lexicon scorer, exactly as the card allowed.
4. **Throttle is the binding constraint, not the API.** Observed
   ~30–38 HTTP-429s per host per 90min with only a handful of successes
   through; effective fleet throughput ≈ 5 completed units/host/90min.
   The 5s guidance is fantasy under load — plan for hours, not minutes.

## Study re-run (final numbers)

`python3 research/event_news_study.py --placebo 25 --boot 1000 --rescore`

| metric | baseline (RSS only) | +GDELT backfill |
|---|---|---|
| candidates (url-deduped) | 7,440 | 16,687 |
| links | 773 | 1,984 |
| events with ≥1 match | 21 | 60 |
| **scored events** | **16** | **46** |
| verdict | null | **null** |

Key hypothesis stats at n=46 (spearman, bootstrap/placebo as coded):

- a_anticipation: all CAR correlations n.s.
  (`pre_n_vs_absCAR` ρ=-0.13 p=0.41; `pre_burst` p=0.46;
  `pre_sent_vs_car` p=0.57; `pre_sent_vs_absCAR` p=0.15).
- `pre_n_vs_signhit_m5_0`: ρ=-0.50 **p=0.016** (n=23) — the only
  sub-0.05 cell, and it is *negative*: more pre-window chatter →
  *lower* sign-hit rate. Across ~15 tested cells one p≈0.02 is within
  multiple-comparison noise; also plausibly real (heavily-covered
  events are the chaotic ones — FOMC/CPI prints — where direction is
  genuinely harder). Flagged, not claimed.
- b_momentum: all n.s. (drift_vs_car_p20 p=0.50; post_slope p=0.17).
- c_informed: `pre_n_vs_day0_n` ρ=0.73 p<0.001 — mechanical (same
  event, correlated coverage); not a signal.
- d_placebo CAR-side (the honest leg): `absCAR_m5_0` real 0.98% vs
  plac 0.92%, p=0.60; `car_p20` p=0.89 — **null**.

## The tautology caveat — now stronger, not weaker

The 2026-12-16 report already flagged that `d_placebo.pre_n`
(real 13.3 vs plac 0.005 items, p=0) is mechanical: candidates are
matched by event-specific terms, so chatter concentrates near event
dates by construction. The GDELT backfill makes this *worse*, not
better: GDELT candidates literally only exist inside ±16d windows we
queried around catalog events, so placebo (non-event) days have ~zero
GDELT candidates by construction. **`d_placebo.pre_n` must be ignored
for this pool.** The informative placebo comparisons remain the
CAR-side ones (`absCAR`, `car_p20`) — both null at n=46.

Corollary for future backfills: event-targeted candidate fetches
inflate pre_n vs placebo permanently; any honest placebo test on this
pool needs either (a) CAR-side metrics only, or (b) a general-coverage
GDELT pull (broad queries, not per-event) so placebo days also carry
candidates.

## Done-when assessment

- ✅ scored-event count materially >16: **46** (2.9×).
- ✅ ≥50 events with pre-window coverage: **60 matched** (46 scored +
  CAR-less matches); ~15 catalog events have dense GDELT windows.
- ✅ report states whether hypotheses survive with real n: **they do
  not — NULL at n=46.** That is a verdict, not a failure.

## What remains / how to continue

- 226 plan units unfetched (mostly rank-1 moc + rank-2 class). The
  raw cache + `--shard i/6` make resumption trivial: re-ship
  `gdelt_event_backfill.py` + `gdelt_plan.jsonl` to the hosts and
  rerun `--fetch` — cached windows skip instantly. A second ~90min
  wave would roughly double catalog coverage; class-archive units
  (broad queries) need ~3 requests each and are the expensive tail.
- Alternative for class events: narrower per-class queries or accept
  RSS-pool-only coverage (class dates are recent — Oct/Nov/Dec 2026 —
  where the RSS pool is already dense).
- Files: `research/gdelt_event_backfill.py` (plan/fetch/merge/status),
  `research/gdelt_harvest_raw.py` (raw-cache → candidates for units
  cut off mid-bisect), `scripts/collect-gdelt-shards.sh` (fleet
  collection), `data/gdelt_plan.jsonl`, `data/gdelt_raw/` (72 files),
  `data/gdelt_harvested.jsonl`, study outputs under `data/event_news_*`.
