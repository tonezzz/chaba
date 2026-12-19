# Dispatch outcome — lab-cataloged-events-batch

Task: run `research/event_pipeline.py` on the 4 cataloged-not-studied
event classes (rights_issue, shareholder_meeting, political_protest,
political_event); prereg → CAR [-1,+1]/[-1,+5]/[-1,+21] → era-split →
placebo → verdict; update taxonomy + regenerate coverage.

## Result — all 4 classes scored, commit ae538a5059b

| class | n | verdict (recorded) | note |
|---|---|---|---|
| rights_issue | 93 | MONITOR | effectively thin: max 4 events/ticker, no cell reaches min_n; 9/168 underpowered hints, direction-consistent with dilution |
| shareholder_meeting | 1582 | NULL | mechanical best-cell PROMOTE (4/726 cells) discounted — survivors at chance expectation AND 32.6% of meeting xdates coincide with dividend XD (anchor contamination); recorded NULL honestly |
| political_protest | 15 | NULL | thin-n; all 3 windows p>0.22 |
| political_event | 24 | PROMOTE (mechanical) | SET [-1,+21] +3.71% p=0.010 era-stable; heavy caveats (thin-n, overlapping crisis clusters, likely mean-reversion selection) — follow-on card OPS-2749 filed |

## What changed

- `experiments/fdi-sector-impact/event_study.py` — added `m1p1`/`m1p5`/`m1p21`
  (-1,+1 / -1,+5 / -1,+21) to `WINDOWS` (additive; other studies filter
  by their own window lists).
- `research/event_pipeline.classes.yml` — 4 new config rows
  (pit_th/entity_field for the SET corp-action classes; series-on-SET-index
  for the market-wide political classes).
- `research/prereg/{rights_issue,shareholder_meeting,political_protest,political_event}.yml`
  — preregs committed before scoring (pipeline enforces this).
- `docs/ssot/event-taxonomy.yml` — 4 rows → status:verdict with verdicts,
  notes, cards, last_studied.
- `docs/ssot/generated/event-coverage.yml` — regenerated; cataloged
  backlog now empty (0 cataloged; only 2 harvested remain).
- `docs/reports/event-batch-cataloged-2026-12-19.md` — full report.

## Environment notes (for future dispatches on idc02)

- No pandas in system python; used `/tmp/gmw2-venv` (pandas 3.1.2 +
  scipy + numpy; I pip-installed pyyaml into it). If /tmp is wiped,
  recreate: `python3 -m venv /tmp/gmw2-venv && pip install pandas scipy pyyaml`.
- Data via `$DATA_DIR` symlinks (gitignored, safe):
  `experiments/fdi-sector-impact/data/{set_stocks,us_prices}` and
  `experiments/gold-thb-usd-causality/data/set_pit_stocks{,_tr}`.
- Regenerating coverage on this host nulls `last_run` for classes
  whose pipeline JSON lives in another worktree (gitignored outputs)
  — expected, best-effort field.

## Verification

- `python3 scripts/event-coverage.py` → cataloged: 0, verdict: 17.
- YAML validation passed in pre-commit (SSOT validation + optimize gate).
- Machine outputs: `experiments/fdi-sector-impact/data/event_pipeline_<class>.{csv,json}`
  (gitignored). Report has per-class cell tables.

## Follow-ons

- OPS-2749 `robustness-pass-political-event-promote-6a09ca` (backlog):
  subtype split + cluster dedup + tradability before any strategy claim.
- Not filed (noted in report): pooled cross-sectional rights_issue
  design; meeting-only anchor harvest.

lessons:
- shareholder_meeting mechanical PROMOTE was a mirage: 4/726 cells ≈ chance expectation, and 32.6% of meeting xdates coincide with dividend XD — always check anchor contamination + powered-cell count before believing a best-cell PROMOTE.
- idc02 has no pandas in system python; /tmp/gmw2-venv (pandas+scipy) works after `pip install pyyaml` — check for it before building a new env.
- pit_th corporate-action classes need `experiments/gold-thb-usd-causality/data/set_pit_stocks{,_tr}` and fdi assets need `experiments/fdi-sector-impact/data/{set_stocks,us_prices}` — symlink both from $DATA_DIR (real dirs, not whole-dir symlinks, so gitignored outputs stay writable).
- event_study.WINDOWS is the shared window vocabulary; consumers extend it (event_calendar/pead pattern) — adding keys is additive-safe because studies filter by their own lists.
