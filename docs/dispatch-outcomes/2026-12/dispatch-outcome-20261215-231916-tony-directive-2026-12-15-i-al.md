# Dispatch outcome — royal-establishment-group-factor-study-a-59329d (attempt 2)

## What happened

Attempt 1 (task 20261215-115306) completed the full study and committed it on
`dispatch/20261215-115306-tony-directive-2026-12-15-i-al`, but merge-sweep
aborted on add/add conflicts in three dated VI-assessment files that a
concurrent session had also generated:
`docs/reports/assessments/{IRPC.BK,SCC.BK,index}-2026-12-15.md`.
Tony answered the merge-conflict request with "resolve".

This attempt cherry-picked both commits (`0aa8ad1`, `e08f94a`) onto current
HEAD and resolved the conflicts:

- `IRPC.BK-2026-12-15.md`, `SCC.BK-2026-12-15.md` — took the study branch's
  versions (strictly richer: populated BUSINESS summary + bars-derived
  metrics; scorecard values identical).
- `index-2026-12-15.md` — regenerated as a union of both runs: 13 drafts
  (10 royal-cluster + OR/APT/BCPG from concurrent sessions), with
  inverted-sector flags recomputed per row.

## Deliverables (all committed on this branch)

- `docs/reports/royal-group-factor-2026-12-15.{md,json}` — full H1–H4
  comparison vs sector-matched peers; honest n = 5 control groups
  (exploratory per spec).
- `docs/reports/royal-establishment-group-map-2026-12-15.csv` — cluster
  membership + confidence tiers (OPS-2525 registry not merged; seeded
  manually per spec).
- `scripts/royal-group-study.py` — reproducible study script.
- 10 vi-assess drafts under `docs/reports/assessments/*-2026-12-15.md`
  (SCB, SCC, SCGP + state/royal-adjacent names; SCG.BK intentionally not
  drafted — see below).

## Headline findings (from the report)

- H1 valuation premium: NOT supported as uniform effect — sector-mix
  artifact; within-sector signs flip.
- H2 lower risk: directionally supported (vol 20.7% vs 22.7%, maxDD
  -58% vs -63%, beta 0.94 vs 1.06).
- H3 political insulation: NOT supported — cluster underperformed peers
  on 6/8 stress events; sold off harder when stability was threatened.
- H4 earnings quality: mixed — SCB is the smoothest name in the study;
  state-energy names are the worst.

Notable data finding: SET ticker `SCG` is now Ratch Pathana Energy —
the SCG group flagship trades as `SCC`. Documented in report caveats.

## How to verify

- `git log --oneline -3` — two cherry-picked commits + this outcome.
- `python3 -m py_compile scripts/royal-group-study.py` — clean.
- `python3 -c "import json; json.load(open('docs/reports/royal-group-factor-2026-12-15.json'))"` — valid.
- `docs/reports/assessments/index-2026-12-15.md` lists all 13 drafts.

lessons:
- Dated assessment files (`docs/reports/assessments/*-<date>.md` +
  `index-<date>.md`) are per-run last-writer-wins artifacts — concurrent
  dispatches generating same-day drafts will add/add conflict on merge;
  resolve by unioning index rows and preferring the richer draft body.
- OPS-2525 group registry was not merged; royal cluster was seeded
  manually with confidence tiers — re-run `scripts/royal-group-study.py`
  once the registry lands to upgrade membership from guesses to tags.
- Yahoo `.BK` fundamentals coverage is patchy (AOT/BTS/GULF/BANPU broken
  or absent) and SET renamed `SCG`→Ratch Pathana (flagship = `SCC`) —
  verify ticker identity on set.or.th before drafting vi-assess files.
