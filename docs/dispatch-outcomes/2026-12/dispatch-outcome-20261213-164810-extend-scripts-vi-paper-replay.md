# Dispatch outcome — vi-replay-underperformance-decomposition

Card: `vi-replay-underperformance-decomposition` (OPS-2327)
Branch: `dispatch/20261213-164810-extend-scripts-vi-paper-replay`

## What happened

The card's deliverable already existed when this dispatch started:
commit `9a9d37a658b` on `origin/feat/vi-replay-ablate` ("vi-paper:
replay ablation sweep — locate the -22.6pp gap (OPS-2327)", authored
Devin Fleet 2026-12-13 16:48 +0700 — ~30s after this dispatch
spawned) implements the `--ablate` flags and the 13-variant report.
Its worktree (`~/CascadeProjects/wt-vi-ablate`) was deleted before
the branch could merge, so the work was stranded off the dispatch
path.

This dispatch cherry-picked that commit onto its own branch
(`8eb447e88cb`) so the standard dispatch merge lands it, then
independently verified the results.

## Verification (re-run on tony-macbook)

Copied the owner snapshot (`/tmp/vi-owner-snap.json` -> gitignored
`data/vi-paper/owner-snapshot.json`) and re-ran variants; all match
the published table in `docs/reports/vi-replay-ablation-2026-12-13.md`
exactly:

- baseline: +46.1% vs +68.7% bench = **-22.6pp**
- `--cap-n 6`: +62.3% = **-6.5pp** (best variant)
- `--neutral-comp valuation`: +55.8% = -12.9pp
- `--no-mos --force-quintile`: +32.4% = -36.4pp

The 13 variant JSONs from the original sweep remain in
`/tmp/vi-ablate/` on tony-macbook (ephemeral; regenerable via the
flags — commands in the job-trail yml).

## Verdict (from the report)

Drag is **diffuse but concentrated**: gate machinery works
(quintile-only -36.4pp, no-MOS -32.4pp, earnings_consistency
protective), while `owner_alignment` + `valuation` components
(w30 combined) carry the anti-predictive weight (-12.9pp each when
neutralized). `cap-n=6` recovers ~16pp — top of the gated ranking is
where the score still discriminates. Gate threshold is noise.

## Files

- `scripts/vi-paper-replay.py` — new flags (cherry-picked)
- `docs/reports/vi-replay-ablation-2026-12-13.md` — the report
- `docs/ssot/jobs/trading/2026-12-13-vi-replay-ablation.yml` — trail
- this file

lessons:
- A parallel session can land the same card's work minutes before a
  dispatch spawns; always `git branch -r` + fetch feat/* branches and
  check /tmp for sweep artifacts before re-implementing — cherry-pick
  + verify beats duplicate work.
- `data/` is gitignored: replay variants need the host-local
  `data/vi-paper/owner-snapshot.json`; `/tmp/vi-owner-snap.json` on
  tony-macbook is a usable copy (absent => neutral-owner-equivalent).
- Dispatch worktrees can be deleted while their branch lives on
  origin — the commit is recoverable via `git fetch origin <branch>`.
