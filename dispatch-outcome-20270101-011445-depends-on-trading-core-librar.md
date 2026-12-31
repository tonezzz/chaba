# Dispatch outcome — trading-tracks-consolidation (OPS-3710)

Date: 2027-01-01 · Host: con01 · Branch: dispatch/20270101-011445-depends-on-trading-core-librar
Attempt 2 (attempt 1 died on the devin-lane daily_cap gate before starting).

## Result: done — CLI layer added, done-condition verified end-to-end

Waves 1+2 (PRs #619, #623, merged 2026-12-31) had already done the file
moves: all 49 `vi-*` → `scripts/trading/vi/`, set/gold ops wrappers +
`settrade_*` → `scripts/trading/{set,gold}/`, all ssot.jobs.yml ExecStarts
+ generated units repointed. The one spec item still missing was the
"ONE entry CLI per track that imports trading_core" — this dispatch
built it and re-verified the whole done condition.

## What changed (commit 0d7654db004)

- `scripts/trading/_trackcli.py` — shared dispatcher: `--list` /
  `--status` (via `trading_core.registry`), file-stem subcommands with
  unambiguous-suffix resolution, verbatim arg passthrough (script
  `--help`/flags reach the real argparse), `.sh`→bash, experiment `.py`
  prefer `<exp>/.venv/bin/python`, cwd = repo/experiment root matching
  job convention.
- `scripts/trading/{vi,set,gold}/__main__.py` — `python3
  scripts/trading/<track> ...` is now the single entry per track.
  Inventories: vi=49, set=78, gold=196 scripts — all invoked in place,
  nothing copied. set reaches `experiments/gold-thb-usd-causality`
  set-named files + `scripts/{lab,ops}/settrade_*` + fdi `set_*`;
  gold owns the rest of the gold-thb-usd-causality lab (partition rule:
  stem matching `set_*`/`*_set_*`/`set50_*` → set, else gold —
  documented in `scripts/trading/gold/__main__.py`).
- `scripts/trading_core/registry.py` — fixed latent OPS-3707 off-by-one:
  `DEFAULT_REGISTRY` used `parents[3]` but the module sits one level
  shallower than `market_data/bars.py`; repo root is `parents[2]`.
  Broke on first real consumer (`--status`); nothing on master called
  the default path before.
- `docs/ssot/jobs/trading/2027-01-01-trading-tracks-consolidation.yml` —
  trail doc: layout, partition rule, CLI usage, verification evidence.

## Verification

- **Loose scripts**: `scripts/` top level has zero `vi-*`/`set-*`/`gold-*`
  loose trading scripts. Trading-adjacent leftovers are spec-exempt:
  `candle-backtest.py` (spec: "stays shared"), `portfolio_*`,
  `picks-tracker-commit.sh`, `etoro-*`, `tns-estatement-positions.py`,
  `royal-group-study.py`, `trade-lesson-*` (education tooling, not
  trading tracks).
- **ExecStarts**: audited all ssot.jobs.yml exec + `cd`-relative script
  paths (121 tokens) — every trading path resolves. Only misses are
  non-trading jobs referencing sibling checkouts or genuinely-absent
  ada/ops scripts (pre-existing drift, unrelated).
- **Dry-runs** (all rc=0, artifacts confined to scratch):
  - vi-paper-refresh: `vi-paper.py refresh --thai 10` with
    `VI_PAPER_LEDGER`/`VI_PAPER_REPORT_DIR`/`VI_PAPER_NOTIFY_DRYRUN=1`/
    `VI_AUTO_PROMOTE=0` overrides — full pipeline ran (10 scored, 83/83
    bars, 14 shadow NAVs, top-quintile select=3, ledger+report to
    scratch). `--thai 2` correctly trips the ≥3-selected abort guard.
  - set-paper-trade: `python3 scripts/trading/set set-paper-trade
    --from 2026-12-12 --tag cli-dryrun` under scratch `HOME` — rc=0,
    wrote only to scratch `~/set-eval/paper`; CLI auto-picked the
    experiment `.venv`.
  - gold-paper-trade: `python3 scripts/trading/gold paper-trade
    --from 2026-12-01 --tag cli-dryrun` under scratch `HOME` (with
    `~/CascadeProjects/chaba` → worktree symlink feeding the script's
    HOME-relative `LAB`) — rc=0, wrote only to scratch `~/gold-eval/paper`.
- **Tests**: 83 vi/candle pytest green; `py_compile` clean on all new
  files. `git status` shows only the 6 intended files; `.venv`,
  `data/` symlinks and caches are gitignored.

## Notes / boundaries

- Jobs keep direct ExecStart paths — the CLIs are the discovery +
  uniform-invocation layer, not a job dependency (zero job risk).
- `experiments/trading-strategy-eval/` is OPS-3709's tree — not indexed.
- `experiments/fdi-sector-impact/` non-set files and `event-*`
  experiments remain self-contained (not in this card's track groups).
- Only 5/43 vi scripts import trading_core so far — core adoption is
  incremental by design (OPS-3707 extracted the lib; migration is
  per-script follow-up, not this card).
- Pre-existing non-trading drift noticed (not fixed, out of scope):
  ssot.jobs.yml references `scripts/ada/memory_digest.py`,
  `scripts/ops-health-report.py`, `scripts/ocb-eval.py`,
  `tests/bench/orch-bench.py`, `scripts/nest-bench-update.py` which do
  not exist in the repo.

## spec_coverage

```yaml
spec_coverage:
  - item: "group scripts into tracks — vi-quant, set-research, gold, misc trading (candle-backtest shared/core)"
    status: done
    note: "waves 1+2 moved vi-*->scripts/trading/vi/, set/gold wrappers->scripts/trading/{set,gold}/; set/gold bulk already lived in experiments/gold-thb-usd-causality/; candle-backtest.py stays shared at scripts/ and imports trading_core; zero loose vi-/set-/gold- at top level verified"
  - item: "each track gets ONE entry CLI importing trading_core; per-experiment scripts invoked by CLI, not copied"
    status: done
    note: "scripts/trading/{vi,set,gold}/__main__.py + _trackcli.py — `python3 scripts/trading/<track>`; --status uses trading_core.registry; set/gold index experiment scripts in place (78/196 entries); experiments/trading-strategy-eval excluded (OPS-3709 tree)"
  - item: "update ssot.jobs.yml ExecStart paths + commit-wrapper .sh atomically with moves"
    status: done
    note: "done by waves 1+2 (PRs #619/#623); this dispatch changed no ExecStart — verified all 121 trading path tokens resolve"
  - item: "docs/reports/*.json ledger paths keep resolving"
    status: done
    note: "no ledger path changes; vi-paper-ledger.json untouched (dry-run used VI_PAPER_LEDGER override)"
  - item: "data/ dirs gitignored — no data moves"
    status: done
    note: "only uncommitted worktree symlinks into gitignored data/ for dry-runs"
  - item: "ssot.jobs.yml changes need job registry re-render if applicable"
    status: done
    note: "no ssot.jobs.yml changes were needed — CLIs are additive"
  - item: "done condition: zero loose vi-/set-/gold- top-level; every trading ExecStart resolves; dry-run one job per track succeeds"
    status: done
    note: "all three verified on con01 — see Verification section"
```

## Lessons

- `trading_core/registry.py` `parents[N]` off-by-one: module depth differs
  between `scripts/trading_core/*.py` (parents[2]=root) and
  `market_data/*.py` (parents[3]=root) — verify per-file before copying
  the idiom.
- gold/set paper jobs hardcode `Path.home()` paths (`LAB =
  ~/CascadeProjects/chaba/...`, `OUT = ~/gold-eval/paper`) — dry-run
  safely with `HOME=<scratch>` plus a `~/CascadeProjects/chaba` symlink
  to the worktree; outputs stay out of the real home.
- `python3 <dir>` executes `<dir>/__main__.py` — clean per-directory CLI
  pattern; pre-parse argv manually or argparse eats the wrapped script's
  `--help`.
- `vi-paper.py refresh` aborts (rc=2, ledger untouched) when selection
  yields <3 names — tiny `--thai/--limit` dry-runs need ≥~6 scored names;
  the abort path itself is worth verifying once.
- Experiment scripts need numpy/pandas — create
  `experiments/gold-thb-usd-causality/.venv` (gitignored) in the
  worktree; the track CLI auto-prefers it, matching prod layout.
