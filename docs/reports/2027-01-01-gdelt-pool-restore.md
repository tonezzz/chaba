# GDELT pool restoration — canonical store repaired, verdict re-run at restored coverage

**Date:** 2026-01-01 · **Card:** lab-gdelt-pool-merge-stranded
**Restores:** `docs/reports/2026-12-18-gdelt-backfill-event-news.md`
**Follows:** `docs/reports/2026-12-16-event-news-window-study.md`

## TL;DR

- **Shard survival check: total loss.** All 6 fetch hosts rebooted
  2026-12-25..12-30; `/tmp/gdelt_run/` (cand.jsonl + raw caches) was
  tmp-cleaned everywhere. Deep find for `gdelt_plan.jsonl`,
  `cand.jsonl`, `gdelt_candidates.jsonl`, `gdelt_harvested.jsonl`,
  `news_candidates.jsonl` across /tmp, /var/tmp and ~ on all hosts +
  mn01 local: zero hits. The merged 16,687-row pool existed only ~3h
  inside the deleted dispatch worktree.
- **Re-fetched instead.** Regenerated `gdelt_plan.jsonl` (254 units —
  catalog files unchanged since 12-16 except `news_events_th.jsonl`
  which gained 3 events → +3 rank-0 units vs the original 251) and
  re-ran the same 6-host `--shard i/6` fleet for ~2.4h under the same
  ~1req/few-min/IP throttle. Yield: **25 top-level units, 93 raw
  files, ~14.3k cand recs + 23.1k harvested recs** — comparable to the
  original run's 25 units / 72 files.
- **Canonical pool restored on idc03.** `--merge` against the live
  served-checkout pool: **+12,881 GDELT candidates** (feed="gdelt")
  → `news_candidates.jsonl` now **34,903 rows** (was 22,022 RSS-only).
  API-verified: `GET /news-candidates` total=34,902 and serves
  feed=gdelt rows.
- **Study re-run does NOT reproduce n_scored≈46.** On the canonical
  pool: **n_scored=66**, matched=86, links=4,527, script verdict
  "weak-positive". On a faithful reconstruction of the 2026-12-18
  pool (RSS rows with fetched_at ≤ merge time = 7,454 ≈ original
  7,441, + same GDELT sources): **n_scored=59**, matched=77,
  verdict "weak-positive".
- **The n=46 NULL verdict is not reproduced — it is superseded, not
  refuted.** The "weak-positive" verdict string is driven by
  `b_momentum/post_slope_vs_car_p20` (n≈9-10, ρ≈0.73, p≈0.01-0.03 — a
  fragile tiny-n leg that flipped before at n=29 and dissolved at
  n=46) plus the already-documented tautological `d_placebo/pre_n`
  leg. Every honest CAR-side cell (a_anticipation, robust_adequate,
  d_placebo absCAR/car_p20) remains non-significant → **verdict-dead
  stands** per the screens-harness disqualification rules.

## Why n differs from 46 — all explained, none alarming

| factor | original (12-18) | restoration (01-01) |
|---|---|---|
| RSS pool rows | 7,441 url-deduped | 22,022 (canonical grew ~3×) |
| GDELT candidates merged | +9,246 | +12,881 (+39%) |
| catalog events | 252 (98 catalog + classes) | 255 (+3 TH news events) |
| scored events | 46 | 59 repro / 66 canonical |

The +39% GDELT yield vs the stranded merge comes from deeper bisect
coverage (93 vs 72 raw files — the harvest pass picks up every cached
sub-window, including units cut off mid-bisect) plus 3 extra catalog
units. GDELT artlist for historical windows is stable; the extra rows
are real coverage the original run simply didn't finish collecting.

## Reproduction recipe (for the record)

```
# plan (catalog+classes; needs pandas venv)
python3 research/gdelt_event_backfill.py --make-plan --include-classes
# fleet fetch — ship script+plan to /tmp/gdelt_run on each host,
# then per host i in 0..5:
nohup python3 gdelt_event_backfill.py --fetch --shard i/6 \
    --interval 6 --budget-min 150 --plan gdelt_plan.jsonl \
    --rawdir raw --out cand.jsonl > fetch.log 2>&1 &
# collect cand.jsonl + raw/*.json from all hosts, then:
python3 research/gdelt_harvest_raw.py --rawdir data/gdelt_raw \
    --plan data/gdelt_plan.jsonl --out data/gdelt_harvested.jsonl
# canonical merge (on idc03 served checkout — dedupes vs LIVE pool):
python3 research/gdelt_event_backfill.py --merge --src <cand+harvested>
# study
python3 research/event_news_study.py --placebo 25 --boot 1000 --rescore
```

Raw caches survive at `/tmp/gdelt_run/raw/` on tony-dell, idc03, mn01,
con01, idc02, tony-omen until next reboot/tmp-clean — a future
`--fetch` resume skips every cached window for free (extend coverage
toward the 229 unfetched plan units).

## Caveats / follow-ups

- **12,881 unreviewed feed=gdelt rows** now sit in the canonical pool's
  review queue alongside RSS candidates. They are study inputs, not
  promotion candidates — consumers of `?state=unreviewed` may want to
  filter `feed!=gdelt` or bulk-mark them reviewed. (Same exposure the
  original merge would have had, had it landed.)
- The canonical pool contains **one pre-existing malformed JSONL line**
  (line ~7428, truncated `feed:"set-index"` row, fetched 2026-12-16) —
  predates this work; all readers skip it (`except ValueError`).
- `d_placebo.pre_n` remains tautological for this pool (GDELT
  candidates exist only inside queried event windows) — ignore it, as
  the 12-18 report already ruled.
- Verdict interpretation unchanged: script "weak-positive" ≠ signal;
  the register's `news-event-chatter-car` entry stays `verdict-dead`
  with this run added as evidence (see idea-register findings
  2027-01-01).
