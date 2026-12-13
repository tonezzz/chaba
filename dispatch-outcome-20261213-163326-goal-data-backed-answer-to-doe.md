# Dispatch outcome — sentiment-backfill-backtest (attempt 3, con01)

## Question
Does news sentiment improve gold/SET trading signals? Answered via
historical backtest instead of waiting ~30d for live coverage.

## What this attempt did
Attempt 2 (tony-macbook) completed the work but its branch
(`origin/dispatch/20261213-142526-...`) was never merged — merge-sweep
took only the card YAML after the verified gate failed, and the
auto-merge push lost a non-fast-forward race. This attempt:

- Cherry-picked the 3 stranded commits onto this branch: GDELT
  fetch/build scripts, `score_window.py` SENTIMENT_CSV/OUT_* envs,
  `set_backtest.py` pre-registered F/G/H sentiment variants + cov
  window, jobs doc, attempt-2 outcome doc.
- Re-verified everything end-to-end on con01 (fresh `.venv` with
  pandas 3.1.2 — same as tony-dell's lab venv).
- **Found and fixed a stale-data problem in the gold eval** (below).

## Result

### Backfill (verified)
`news_sentiment_{xau,thb,set}_hist.csv` — 2173 rows each,
2021-01-01 → 2026-12-13, `source=gdelt_timeline`, live-lookback
parity (xau 2d / thb 5d / set 7d trailing windows). Canonical copies +
6 raw timeline JSONs (`data/gdelt_raw/`, 688K) on tony-dell's exec
checkout; also copied into this worktree's `data/` (gitignored).

### Gold eval — TWO reads, verdict refined
- **Attempt-2 numbers reproduce exactly** when run on its
  `returns.csv` (thr OOS 57.98% / sentgate 56.48 / sentaug 52.27 /
  sentsolo 53.87) — but that returns.csv was generated 06:33, BEFORE
  the OPS-2298 `xau_usd.csv` rebuild (e785efa ~13:25: ~180 stale AV
  closes → GC=F, 47 dates appended).
- **On rebuilt prices** (fresh `analyze.py` → `returns.csv`, 3106
  rows): thr OOS 52.29% — the rebuild moved the baseline ~5.7pp.
  Covered span (1495d, 2021-01→2026-12-04):
  - floor 0.10: thr 51.29% (739 calls) vs sentgate 56.08% (378 kept;
    its 361 vetoes sat on days thr hit only 46.26% — vetoes now remove
    net-LOSING calls, opposite of the stale-data read), sentaug
    54.38% (1449; paired diff +27/361, sign-test p=0.171), sentsolo
    54.26% (1397), always-up 49.29%.
  - floor 0.20: sentsolo 56.43% (645) — mild dose-response.
- **Refined verdict:** weak positive association, NOT significant
  (p≈0.17), far below the >60% metric, different call sets — still
  not a promotion case. The construct-seam caveat stands; the live
  lexicon eval ~2027-01-04 remains the decider.

### SET eval (verified, unaffected by the rebuild)
`set_backtest.py --sentiment` reproduced all 6 indices exactly at
floor 0.10 (cov window 2021-01-05→2026-12-11): F_sentgate beats
D_dual_mom on 5/6 but collapses to ~D at floor 0.20; G/H clearly
worse. **No reliable sentiment edge for SET.**

### OPS-2273
The open request on `gold-lab-news-sentiment-v2` was already answered
by attempt 2 (recommend (a) revisit post-coverage; card auto-closed
done). Posted a correction comment there since its answer cites the
pre-rebuild gold numbers — recommendation unchanged.

## How to verify
- `cd experiments/gold-thb-usd-causality`
- Regenerate prices first: `.venv/bin/python analyze.py` (tony-dell's
  stored `data/returns.csv` is STALE — pre-rebuild; flagged on card).
- Gold: `SENTIMENT_CSV=data/news_sentiment_xau_hist.csv
  OUT_JSON=/tmp/sw.json OUT_PREDS=/tmp/p.csv .venv/bin/python
  score_window.py`; covered-span paired stats computable from the
  preds CSV (`sent_score.notna() & actual_xau_ret!=0`).
- SET: `.venv/bin/python research/set_backtest.py` (reads
  `data/news_sentiment_set_hist.csv` by default; `SENT_FLOOR=0.20`
  for sensitivity).
- Evidence doc: `docs/ssot/jobs/lab/2026-12-13-news-sentiment-backfill.yml`
  (`gold_eval` = stale-data read kept for provenance,
  `gold_eval_rebuilt_xau` = clean-data read).

## Notes / blockers hit
- None blocking. GDELT stayed 429-throttled; no re-fetch needed —
  raws are archived and the builder is deterministic.
- analyze.py inner-joins the three price CSVs on common dates — a rebuild that changes the date set (e.g. OPS-2298's 47 appended GC=F dates) shifts returns.csv row count AND values; identical input md5s + identical code should reproduce identical returns.csv, so a mismatch means stale inputs or a different artifact vintage, not magic.

lessons:
- Dispatch branches can be stranded when merge-sweep's verified gate fails — always check `git branch -r | grep <session-id>` and `git merge-base --is-ancestor` before assuming prior work landed; cherry-pick, don't redo.
- Generated artifacts (returns.csv) go silently stale when their inputs are rebuilt — after any data-file fix commit, regenerate downstream artifacts before quoting eval numbers; check input mtimes vs artifact mtimes on the canonical host.
- Eval numbers quoted on a card can rest on pre-fix data — when a same-day data rebuild lands mid-card, re-run the eval before letting the verdict stand; post a correction comment on any card that already consumed the stale numbers.
- GDELT DOC 2.0 artlist reaches only ~3 months; timelinevolraw/timelinetone reach 2017+ in ONE call per theme/mode — use those for historical news backfill.
- score_window.py's `threshold_accuracy_same_days` is NOT same-days-restricted (it's threshold accuracy on all its covered calls) — compute paired stats from predictions.csv yourself for honest variant-vs-baseline reads.
