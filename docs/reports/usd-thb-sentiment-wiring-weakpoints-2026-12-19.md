# USD/THB sentiment wiring + weakpoint assessment (2026-12-19)

Follow-up to `usd-thb-regime-legs-2026-12-19` (same request, focus-inbox
`2026-12-19-134615-report-request.yml`). Tony: "wire it and assess all
the weakpoints before we dig deeper into this direction."

## What "wired" means here — and what already existed

Prior art found (important — do NOT rebuild):

- `data/news_sentiment_{xau,thb,set}_hist.csv` on tony-dell — GDELT
  timeline-tone backfill 2021-01-01 → 2026-12-13 (~2150 covered days),
  built by `research/gdelt_backfill.py` + `gdelt_build_hist.py`
  (card lab-news-sentiment-backfill, runbook
  `docs/ssot/jobs/lab/2026-12-13-news-sentiment-backfill.yml`).
- `research/sentiment_overlay_eval.py` — pre-registered overlay/gate
  eval (OPS-2456), verdict **context-only**:
  `docs/reports/news-sentiment-overlay-eval-2026-12-14.md`.
- Live series `news_sentiment_{asset}.csv` — Google News RSS + lexicon,
  collecting since ~2026-12-05/13 (thb/set seam OPS-2291, xau OPS-2323).
- Publish: daily scores → MDDB `ada-cms-automation/market-sentiment`
  (verified live — my manual run wrote today's doc successfully).

New this session: ran `news_sentiment.py` manually (lexicon scorer,
all 3 assets OK from macbook), pulled canonical CSVs+JSONL from
tony-dell, and built the **per-leg sentiment join**
(`.dispatch-scratch/usdthb_sentiment_legs.py` — zigzag 2% legs ×
sentiment mean/Δ/volume + regime-level rollup + daily corr by lag).

## Wiring result — honest read: construct too weak for leg attribution

| test | result |
|---|---|
| daily corr(sent_thb, ΔUSDTHB) | **−0.02** (lags −2..+2 all ≈0, n=1566) |
| leg sent_mean range | +0.04…−0.01 — hovers near zero on EVERY leg |
| regime sent sd | 0.037–0.039 (2019–25) vs **0.073** (current regime, extremes ±0.4-0.55) |
| news-volume z at pivots | all <0 — no event spikes at recent turns |
| naive divergence flags | fire on ±0.01-0.05 sentiment = noise |

Interpretation: the GDELT thb-tone construct is a smooth, low-amplitude
series (the theme mixes "USD/THB" + "Thai baht" + "baht" — tone is not
directionally anchored). It confirms the OPS-2456 verdict: **context
surface, not an attribution signal.** The live lexicon series is the
construct that might carry directional signal, but it has only ~6 days
(thb) / ~11 days (xau) of history — far too early.

What DID carry signal in this session's leg analysis (recap):
price-vs-driver attribution (DXY/Gold/EUR) and the foreign-flow/news
catalyst read — sentiment adds nothing yet on either construct.

## Weakpoints inventory (evidence-backed)

### Data pipeline

- **W1 — RSS 429 silent day-loss (NEW, live evidence).** Today's
  06:30 `gold-thb-usd-lab` run on tony-dell: all three assets logged
  `fetch failed: HTTP Error 429: Too Many Requests` → "no assets
  produced headlines — nothing written". The 3 feeds are fetched
  back-to-back with no retry/backoff/stagger, and a missed day can
  never be backfilled (RSS is a snapshot). stderr only — nothing
  alerts. xau already shows gaps (missing 12-15, 12-16).
- **W2 — checkout-divergent data freshness.** tony-dell exec checkout
  carries the fresh CSVs as *uncommitted WIP*; master only receives
  them via sporadic commits (last usd_thb.csv commit 12-15). Any
  satellite checkout (this macbook session hit exactly this) analyzes
  silently stale data. Root issue tracked as SYS-2330 (untrack vs
  rescue cadence) — today it produced a false OPS-2671 card (filed,
  corrected, closed same session).
- **W3 — sentiment coverage is days old.** Live lexicon thb: 6 rows
  (12-13→12-18); xau: ~11; set: ~7. The ~2027-01-04 re-test seam
  assumed steady accumulation — W1 puts that at risk.
- **W4 — MDDB `market-sentiment` is a rolling 1-day doc.** No history
  server-side (verified: doc holds only `date: today` + latest scores).
  The market-report page can only ever show "today".
- **W5 — construct seam.** hist (GDELT tone) vs live (RSS+lexicon)
  are different series; anything joined across 2026-12-13/14 must
  split constructs (documented in both scripts, easy to violate).
- **W6 — thb lookback = 120h.** Daily score is a trailing ~5-day mean
  → heavily autocorrelated; effective n ≪ row count. Same for set
  (168h). Per-day "sentiment" is really a week-ish smoothed state.

### Method

- **W7 — ex-post pivots.** Zigzag/change-point prices confirm only
  after reversal; "the price at the change point" is a hindsight
  label, not a tradable level until confirmed.
- **W8 — single-source FX.** THB=X (Yahoo) has failed twice before
  (documented in collect.py); FRED recon is warn-only and can't
  rewrite frozen rows. My 2022-ATH "bad tick?" scare needed an
  external check (frankfurter) — cheap but manual.
- **W9 — daily granularity.** BOT operations and fixings are
  intraday; repo has thb_x_1h/15m on tony-dell (collect_intraday) but
  they're not in tracked data/ here — leg analysis is close-only.
- **W10 — no direct flow/policy data.** The current leg's driver
  (17B THB foreign outflows, rate-gap) came from news, not our
  series. set-foreign-trade.csv is monthly and SET-equity only; no
  daily bond/stock flow or BOT-intervention series is collected.
- **W11 — regime claims are descriptive.** The 7-regime segmentation
  is in-sample; no walk-forward validation that boundaries predict.

## Recommended fixes (carded)

1. **news_sentiment.py**: retry w/ exponential backoff + jittered
   stagger across assets; WARN-level alert (or MDDB ops-event) after
   N consecutive fetch failures; optional same-day second-chance run.
2. **Land the leg-join** as `research/usdthb_sentiment_legs.py`
   (cleaned, reads canonical data dir) so the join is repeatable
   instead of scratch-only.
3. **MDDB sentiment history**: append-only daily doc
   (`market-sentiment-history` or meta-indexed entries) so the CMS
   surface and future evals aren't hostage to the local CSVs.
4. When the live lexicon series has ~30d (≈2027-01), re-run
   sentiment_overlay_eval + the leg-join on the LIVE construct —
   the queued follow-up from OPS-2456 already covers the eval half.
