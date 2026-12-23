# Dispatch outcome — lab-anomaly-sweep (attempt 2, mn01)

## What was done

Tony's batch spec: run 12 pre-registered anomaly hypotheses over all
available Thai/US/gold/FX history using the OPS-0077 era-matched
placebo machinery, report ALL results including NULLs.

Prior attempt died in ~2min (exit=1, tony-dell, likely env/data).
This attempt: populated the gitignored lab data into the dispatch
worktree from tony-dell/idc03 mirrors (set_pit_stocks_tr 289 names
× 12,653 days through 2026-12-18, SET index back to 1975-04-30,
SET50/SET100/MAI/SETHD, spx/us_spx, usd_thb, xau_usd, MPC dates,
rosters.jsonl), pre-registered all 12 hypotheses in
`research/anomaly_sweep.yml` and committed BEFORE scoring, wrote
`experiments/fdi-sector-impact/research/anomaly_sweep.py` reusing
`scheduled_events_lib` + calendar-scan placebo conventions, ran the
full sweep, and wrote the scorecard report.

## Results (full detail: docs/reports/anomaly-sweep-2026-12-19.md)

SURVIVORS (p<0.05 AND era-consistent):
- H1a 5d short-term reversal: +0.85%/5d loser-winner spread, p=0.0025
- H1b/H2 21d momentum + 52w-high nearness: +2.83%/21d spread,
  George-Hwang confirmed on SET
- H3 turn-of-month index timing: +0.44%/4d window on SET, broad
  (all-stock EW also positive) — refines yesterday's NULL
- H4 day-of-week: Mon −13.6bp / Fri +16.4bp, F=17.1, p=0.0005
- H10 XAU January seasonal: +3.8%/mo diff, p=0.0025 (Dec alone NULL)
- H9 SPX→SET lead-lag re-confirmed (co-movement, not tradable alpha)

EXPLICIT NULLS (do not re-tread): H5 MAX/lottery, H6 post-crash
drift, H7 index inclusion (confirms 2026-12-16 canonical), H8 SET
Apr-May/Oct seasonality, H11 USDTHB-BOT cycle, H12 volume-spike
reversal.

## Deliverables (branch dispatch/20261219-134723-tony-we-have-lots-of-history-d)

- `research/anomaly_sweep.yml` — pre-registration (committed pre-scoring)
- `experiments/fdi-sector-impact/research/anomaly_sweep.py` — sweep engine
- `docs/reports/anomaly-sweep-2026-12-19.md` — scorecard + NULL list +
  prior-art map + next steps
- `docs/ssot/idea-register.yml` — 2 new entries
  (set-cross-sectional-anomalies, set-index-calendar-timing) +
  seasonal finding update + experiment_counts
- `experiments/fdi-sector-impact/data/anomaly_sweep_summary.json` —
  machine output (gitignored lab-data path)

Commits: `1f49be1` (pre-register), `23c4dd4` (survivorship caveat
correction), `e36851a` (script + report + register). Not pushed.

## How to verify

```
cd <worktree> && .venv/bin/python experiments/fdi-sector-impact/research/anomaly_sweep.py
cat experiments/fdi-sector-impact/data/anomaly_sweep_summary.json | python3 -m json.tool | head -50
```
Re-run takes ~10-15 min (H7 per-event placebo is the slow part).
Report scorecard table is the human-readable check.

## Caveats

- Decile EW baskets include illiquid names; gross edges NOT yet
  netted vs ~0.7% RT — next step flagged in report/register before
  any promotion talk.
- SET100 Oct-Dec 2005 hole masked in gap-spanning returns (only
  affects SET100-level tests; none of the 12 use SET100 index).
- Survivorship caveat in task text was wrong: PIT tree verified
  delisted-inclusive (corrected in pre-registration before scoring).
- Two tracked data CSVs (usd_thb.csv, xau_usd.csv) were refreshed by
  the rsync pull; reverted to HEAD to keep the diff clean — analysis
  used the fresher on-disk copies (superset of committed data).

lessons:
- Dispatch worktrees need BOTH the .venv (system python3 lacks pandas) AND the gitignored lab data rsync'd from tony-dell/idc03 mirrors — the KNOWN_PITFALLS list covers this; attempt 1 died before getting that far.
- Pre-registration discipline works: committing research/anomaly_sweep.yml before running the script gives an auditable ex-ante record — the SSOT pre-commit hook validates idea-register.yml too, catch YAML typos (missing colon in `contradicts: []`) before commit.
- Permuted-signal placebo on monthly decile sorts (B=400) is cheap and decisive for cross-sectional anomalies; mean-based window placebo (not per-window exceedance) is the right test for calendar effects — it flipped the earlier calendar-scan NULL on TOM.
- Per-event placebo loops (H7-style, B=20 × ~300 events × CAR calcs) dominate runtime (~10min); vectorize or cap B if iterating.
