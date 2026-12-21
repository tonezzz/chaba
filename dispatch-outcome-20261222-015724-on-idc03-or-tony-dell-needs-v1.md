# Dispatch outcome — jev-promotion-gate-dryrun (attempt 2, no-op)

Card: `jev-promotion-gate-dryrun` (program `edge-exhaust-signal-geometry`, ref OPS-2582)
Dispatch: `20261222-015724-on-idc03-or-tony-dell-needs-v1` on idc03

## Result: NO-OP — spec already satisfied upstream

This is a re-dispatch of work that already landed. Timeline reconstructed
from card comms + git:

- 2026-12-21 20:45 — dispatch `20261221-204512` claimed the card, re-ran the
  Jev `/v1/systemone` promotion-gate dry run (the 2026-12-15 free-lane run had
  executed but never wrote up artifacts).
- 2026-12-21 20:50 — merge-sweep posted "zero-commit retry 2/2" against the
  *previous* attempt's empty head (timing: the flag predated the merge below).
- 2026-12-21 21:20 — that dispatch posted its DONE comms entry.
- 2026-12-21 21:26 — branch auto-merged to origin/master (`ac2acb00`),
  delivering commit `7023dda9525` "jev-promotion-gate-dryrun: /v1/systemone
  promote/kill dry run on 9 known verdicts".
- 2026-12-22 01:56 — this attempt claimed the still-`doing` card and ran.

Verified in this worktree (HEAD `45f8019aa50`, which contains `7023dda9525`
as ancestor):

- `docs/reports/edge-exhaust/jev-gate-dryrun-2026-12-21.md` — the spec'd
  report: method, promote/kill table, spec metrics, calibration, per-backend
  results, recommendation.
- `docs/reports/edge-exhaust/jev-gate-dryrun-2026-12-21/` — `run_dryrun.py`
  (36 KB, dossiers full+blind + question specs + backend map) and raw
  `results-*.json` for jevos-student / jevos-blind / gemma{,1b,4b} lanes.

## Spec check against the merged report

- Dossiers with mechanism / universe / PIT verdict / cost stress / DSR-PSR /
  clustered-edge / regime splits — done (9 dossiers; fields enumerated in
  Method).
- Structured Jev question per dossier — done (noul P(promote) + choice
  {promote, hold-incubate, kill-retire} + confidence; full and blind
  variants; 5 `/v1/systemone` backends).
- Metric "does it rank sector-mom12 top?" — answered: rank #1 on full
  variant (p=0.901), #2 on blind (0.645, behind dividend-owner 0.904); the
  promote pair always tops the ranking.
- Metric "does it kill mom6/candlestick?" — answered: yes — lowest two noul
  scores (0.026 / 0.019 full; 0.116 / 0.041 blind), both `kill-retire` at
  ~0.96 confidence; zero false promotes / zero missed promotes at noul@0.5.
- Calibration — answered: +0.62 noul separation full / +0.28 blind, no
  overlap; choice-head confidence tracks correctness (only miss was the
  lowest-confidence answer, 0.075).
- Report with promote/kill table + recommendation — done; recommendation is
  **advisory-only** (one of the three allowed verdicts), pinned to jevos-v5,
  revisit after ~20–30 prospective dossiers.

Nothing left to implement. Re-running the dry run would only re-burn GPU
lane time for identical numbers.

spec_coverage:
  - item: "Build dossiers (mechanism, universe, PIT verdict, cost stress, DSR/PSR, clustered-edge stats, regime splits) from card comms/reports"
    status: done
    note: "9 dossiers in run_dryrun.py, merged via 7023dda9525; fields listed in report Method"
  - item: "Ask Jev structured question per dossier (/v1/systemone)"
    status: done
    note: "noul + choice per dossier x full/blind x 5 backends; raw results-*.json committed"
  - item: "Metric: does it rank sector-mom12 top?"
    status: done
    note: "yes full (#1, p=0.901), #2 blind; promote pair tops both variants — report Metrics"
  - item: "Metric: does it kill mom6/candlestick?"
    status: done
    note: "yes — two lowest noul scores, kill-retire @~0.96 conf, zero errors @0.5"
  - item: "Metric: calibration predicted confidence vs outcome"
    status: done
    note: "+0.62/+0.28 separation, no overlap; low-confidence answers are the only misses"
  - item: "Report docs/reports/edge-exhaust/jev-gate-dryrun-<date>.md with promote/kill table + recommendation gate/advisory-only/reject"
    status: done
    note: "jev-gate-dryrun-2026-12-21.md on master; recommendation: advisory-only"

lessons:
  - "A dispatch can merge its deliverable and still leave the card in `doing` — always check `git log`/card comms for a prior same-card dispatch before re-running; this retry existed only because the 20:50 zero-commit sweep flag predated the 21:26 auto-merge."
  - "merge-sweep's 'zero-commit retry' message can arrive minutes before the dispatch's own merge lands — comms timestamps, not the flag, tell the real order."
