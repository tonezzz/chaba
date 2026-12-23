# Dispatch outcome — mtf-trend-overlay-gold-strategy (2026-10-13)

## What happened

Verification pass, not new implementation. The card's work was already
done by the 2026-12-12 dispatch: `live/mtf.py` + `paper_trade.py`
`--mtf-log/--mtf-gate/--mtf-sell-max/--to` (commit 7ad7ac21a4a) and
observe-only `--mtf-log` on the live job units (b67c800f08a), both
ancestors of this worktree's HEAD. The card was re-queued by the
overnight incremental dispatcher while still in `doing`.

## What I did

- Recovered the full in-sample eval table — the 2026-12-12 card comms
  truncated mid-sentence — from `~/gold-eval/paper/summary_insample-*.json`
  on tony-macbook (7 variants, window 2015-06-01→2026-10-31).
- Wrote `experiments/gold-thb-usd-causality/eval_mtf.py`: reruns the
  variant matrix in-memory against this checkout's data and asserts
  (a) `--mtf-log` reproduces baseline exactly, (b) 0 look-ahead
  mismatches — every Monday's `mtf_w` equals the last completed W-FRI
  week's state (0/612 checked).
- Result: all 7 variants reproduce the stored summaries **to the cent**.
  Verdict unchanged: no gated variant beats baseline on realized P&L
  (buy-gates −170 to −2,464 THB; sellmax-2 strangles exits at 1 rt;
  sellmax-5 realizes less on 3 rt). Per spec the live OOS ledger stays
  observe-only — already deployed; no winner → no v2 spec → no Tony
  veto needed.
- Left the durable trail the truncated comms lost:
  `docs/ssot/jobs/experiments/2026-12-13-mtf-trend-overlay-gold-eval.yml`
  (full table, verdict, caveats, verify commands).

## Commits

- `7d13137d061` — eval_mtf.py + jobs doc (this worktree branch only;
  not pushed, per dispatch rails).

## How to verify

```
UV_CACHE_DIR=$PWD/.eval-tmp/uv-cache uv run --no-project \
    --with pandas --with numpy \
    python experiments/gold-thb-usd-causality/eval_mtf.py
```

Expect the 7-row table matching `~/gold-eval/paper/summary_insample-*.json`,
`mtf-log == baseline: OK`, `mismatches: 0 / 612`.

## Caveats carried forward

- GC=F volume overlay unevaluated in these runs (no
  `gc_f_daily_vol.csv` on tony-macbook; vol5 NaN → filters no-op).
- q/y TF params are practitioner-canon refinements vs the spec's
  literal "2Q ret sign"/"12m ret sign" — flagged in the jobs doc for
  Tony's awareness, same class as prior flagged refinements.

lessons:
- Card comms truncate long reports mid-sentence — put full result tables in docs/ssot/jobs/*.yml (or attach artifacts), not only in comms.
- Dispatch re-queues can re-claim already-merged work: check `git merge-base --is-ancestor <commit> HEAD` and runtime artifacts (~/gold-eval/paper/) before reimplementing.
- paper_trade.py hardcodes LAB/EV/OUT to ~/ paths — for in-worktree evals monkeypatch module constants and run via uv (`UV_CACHE_DIR` inside worktree keeps sandbox happy; system python3 has no pandas).
- `write` tool path typos can silently create stray dirs outside the worktree — double-check absolute paths before writing docs.
