# Batch screen harness v1 — hypothesis configs, not scripts

Idea-evaluation pipeline v1 (card OPS-2448, register:
`docs/ssot/idea-register.yml`). Tony's directive: "computing is cheap and
batch work is efficient — explore in big pictures, test in batches,
define tools to test them in batch." The lab has ~15 bespoke eval
scripts; this harness is the connective tissue that lets a new cheap
test be a **YAML config**, not a new script.

## Layout

```
screens/
  run_screen.py              # runner — config -> plugin -> stats block + run record
  plugins.py                 # plugin registry (builtin.* + subprocess wrappers)
  hypotheses/*.yml           # hypothesis configs — the batch surface
  runs/*.json                # one record per execution (committed evidence)
```

## Run

```bash
python3 run_screen.py --list                              # all configs
python3 run_screen.py hypotheses/seasonal-gold-year-end.yml
python3 run_screen.py hypotheses/x.yml --data /path/to/lab-data
python3 run_screen.py hypotheses/x.yml --dry-run          # validate only
```

Stdlib + PyYAML only — runs on any host (con01 worktrees included).
Plugins needing pandas or the gitignored lab CSVs report
`status: unavailable` and the attempt is still recorded in `runs/`.

## Config schema

```yaml
id: my-test                    # slug — run record filename stem
family: seasonal               # experiment_counts family in idea-register
idea: seasonal                 # register idea id (optional link)
title: what this tests
plugin: builtin.single_series  # see below
params: {...}                  # plugin-specific
```

## Plugins

| plugin | what it wraps | needs |
|---|---|---|
| `builtin.single_series` | generic signal×horizon screen on daily closes — signals: `month_in`, `dow_in`, `tom` (turn-of-month), `close_gt_sma`, `mom_sign`, combinable via `all_of`/`any_of` | just the CSVs named in config |
| `builtin.pair_corr` | lead-lag screen `corr(x_ret[t], y_ret[t+lag])` + sign hit-rate + up/down spread | two CSVs |
| `subprocess` | wraps EXISTING research scripts — `research/signal_screen.py`, `research/regime_calendar_screen.py`, `research/factor_test.py`, plus the fdi-sector-impact event-study scripts via `command:` + `parser:` | lab venv (pandas) + full data dir — exec hosts only |

`subprocess` parsers: `signal_screen_grid`, `regime_calendar_grid`,
`factor_test_stdout`, `news_event_es_cells` (news_event_study.py
sign_hit CSV → basket×window cells), `event_news_study_json`
(event_news_study.py hypotheses JSON → per-test cells, with
semantic disqualifiers for the tautological `d_placebo/pre_n` leg and
the chatter-internal `pre_n_vs_day0_n` cell). The event-study parsers
resolve their data dir from the config's `output:` (repo-relative) or
default to `experiments/fdi-sector-impact/data` in the same checkout.
`command`/`cwd` placeholders: `{data}` `{tmp}` `{repo}` `{lab}`.

`subprocess` example:

```yaml
plugin: subprocess
params:
  command: [python3, research/signal_screen.py, --data, "{data}",
            --out, "{tmp}/grid.csv"]
  parser: signal_screen_grid
  output: "{tmp}/grid.csv"
  cwd: /home/tony/CascadeProjects/chaba/experiments/gold-thb-usd-causality
```

## Stats block (per cell)

`{n, hit_rate, mean_fwd_ret, t_stat, spread, net_spread,
per_year_consistency, replicate, survive, multiple_testing_flag}`

- `spread` = mean fwd ret when signal true − unconditional mean (same window)
- `net_spread` = spread − `cost_bps`/1e4 (rough per-period cost haircut)
- `replicate` = edge vs SAME-HALF unconditional positive in both date halves
  (anti-curve-fit gate, same spirit as signal_screen.py's split-half rule)
- `survive` = n>=min_obs AND replicate AND |t|>=1.5 AND net_spread>0 —
  cheap-screen grade only; decision-grade verdicts still need the
  pre-registered criteria on the card
- `multiple_testing_flag` = family + ~N declared tests from
  idea-register `experiment_counts` → apply BH-FDR q=0.10 before claiming

## Accounting

Every run (ok, unavailable, or error) writes `runs/<id>-<ts>.json`.
`scripts/idea-status.py` reports declared family totals + observed
harness runs — that pair IS the experiment-count / FDR-disclosure
surface (scope addition to OPS-2448).

## v1 → v2 path

v1 wraps existing tests as plugins and adds the two generic builtin
engines. v2 (not built): batch runner over ALL configs in one shot,
per-family FDR correction computed automatically, register auto-update
of stage/findings from surviving cells, dispatch primer auto-running
crosscheck + cheapest-config selection.
