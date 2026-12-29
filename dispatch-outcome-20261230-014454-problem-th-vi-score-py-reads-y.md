# Dispatch outcome — vi-set-pit-fundamentals (OPS-3299, attempt 3 / verify)

## What changed / was found

**No new work required — the full spec was already delivered and merged
to master by attempt 2 (idc02, 2026-12-29 21:59), auto-merged as
`1ea7057b` at 22:31.** This run (con01, `task_class: verify_only`)
verified the merged artifacts against the card spec; nothing was
missing, so this dispatch produces only this outcome doc.

Verified in this worktree (HEAD `e49906ad352`, contains `1ea7057b`):

- `docs/reports/vi-set-pit-audit-2026-12-29.md` — acceptance report:
  per-field lookahead table (source / timestamp used / true public
  availability / lag days / verdict) + quantified naive-vs-PIT score
  and rank deltas on the 2024-2025 sample (87 names x 8 quarter-ends,
  696 name-dates). Headline: period-end keying inflates scores at FY
  boundaries — 2024-12-31 mean +2.30 / max +29.59 (TFG), 2025-12-31
  mean +2.54 / max +23.17 (STECON), 12 gate flips; measured annual
  filing lag median ~56d, p90 ~60d, tail ~240d+.
- `docs/reports/vi-set-pit-audit-2026-12-29.json` (75k lines) — spot-
  checked `deltas.overall` and `per_date["2024-12-31"]` against the
  report tables; numbers match exactly (696 name-dates, mean +0.82,
  mean|Δ| 1.30, max|Δ| 29.59, rank mean|Δ| 2.99/max 63, 12 flips).
- `scripts/vi-set-pit-audit.py` (731 lines, new) — filing-date map
  builder + 3-arm re-score harness; compiles clean.
- `scripts/vi-score.py` — `--pit-dir <dir>` flag + `load_pit_fundamentals()`
  / `_pit_public_date()`. Diff vs merge parent is additive-only: the
  only removed lines are the unconditional `y = Yahoo(...)` /
  `fetch_fundamentals(...)` calls, now behind `args.pit_dir is None`.
  Gate/selection/scoring untouched; `vi-paper.py`/`vi-paper-replay.py`
  untouched (not in merge diff). `y` is only dereferenced inside
  `fetch_fundamentals`, unreachable under `--pit-dir`.
- Functional check: exercised `load_pit_fundamentals` with a synthetic
  PIT record — per-statement-group filing gating, `any`-group fallback,
  `asof+150d` fallback for unmapped periods, default run-date cutoff,
  and missing-file RuntimeError all behave correctly.
- Trail doc `docs/ssot/jobs/analysis/2026-12-29-vi-set-pit-audit.yml`
  present.

Why the card re-dispatched: attempt-2's unit exited 1 (finish-report
exit-code) so merge-sweep initially failed the verified gate and
returned the card to backlog; a later sweep pass pushed and auto-merged
the branch anyway (22:31), then idc03's retry-cap cooldown re-armed the
still-open card. The work landed; only the card state lagged.

## How to verify

```
git merge-base --is-ancestor 1ea7057b HEAD   # merged work present
git show --stat 1ea7057b                    # 6 files: report md+json,
                                            # jobs yml, vi-score.py,
                                            # vi-set-pit-audit.py, outcome
python3 -m py_compile scripts/vi-score.py scripts/vi-set-pit-audit.py
sed -n '1,88p' docs/reports/vi-set-pit-audit-2026-12-29.md
```

Re-running the audit needs the gitignored data store (not in this
worktree): pull `set50_factsheets/*.jsonl` panels +
`data/{vi-backtest/timeseries,vi-score/fundamentals}` caches from
tony-dell per the report's Method section, then
`python3 scripts/vi-set-pit-audit.py [--emit-store]`.

spec_coverage:
  - item: "(1) download SET factsheet/XLS fundamentals with true filing dates for the backtest window"
    status: done
    note: "Reused already-harvested tony-dell set50_factsheets panels (xlsx_panel 58 tickers + fundamentals_panel 931 tickers) carrying true filing timestamps; reproduction steps documented in report Method section. Merged in 1ea7057b."
  - item: "(2) re-score TH universe filing-date-lagged; score/rank deltas vs Yahoo keying + per-field lookahead table"
    status: done
    note: "docs/reports/vi-set-pit-audit-2026-12-29.{md,json}: 3 arms x 87 names x 8 quarter-ends 2024-2025; lookahead table + score/rank deltas verified against JSON."
  - item: "(3) optional PIT source behind a flag in vi-score.py ingest (rule unchanged)"
    status: done
    note: "--pit-dir flag + load_pit_fundamentals/_pit_public_date; additive-only diff verified; functionally tested with synthetic PIT record; default Yahoo path unchanged."
  - item: "acceptance: report with lookahead table + quantified 2024-2025 delta; PIT path exists; default live scorer unchanged"
    status: done
    note: "All three artifacts committed and merged; vi-paper.py untouched; gate/selection/scoring unmodified."
  - item: "constraints: read-only first; MUST NOT change vi-score.py gate/selection or live vi-paper.py"
    status: done
    note: "Merge diff touches only ingest branching in vi-score.py; vi-paper*.py absent from diff."

lessons:
  - "A dispatch unit exiting 1 AFTER its branch was pushed still gets auto-merged by a later merge-sweep pass — check `git merge-base --is-ancestor` and card comms before re-doing work; this card's spec was fully satisfied upstream."
  - "Card `action.task_class: verify_only` means the queue already classified the remaining work as verification — a no-op-with-evidence finish is the correct outcome when the deliverables are merged."
  - "vi-score.py --pit-dir store records are per-symbol JSON {quoteSummary, timeseries, pit:{filing,type_group,fallback_lag_days}}; timeseries is {type:{asof:value}} — a 20-line synthetic record exercises the whole ingest filter offline."
