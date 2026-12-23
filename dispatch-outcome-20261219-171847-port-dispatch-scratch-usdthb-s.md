# Dispatch outcome — port usdthb_sentiment_legs.py to research/

Card: land-usdthb-sentiment-legs-py-per-leg-se-769d7b (ref OPS-2678)
Branch: dispatch/20261219-171847-port-dispatch-scratch-usdthb-s
Commit: 78c6c21c27d (2 files, +342)

## What changed

- `experiments/gold-thb-usd-causality/research/usdthb_sentiment_legs.py`
  (new, 290 lines) — clean port of the 2026-12-19 tony-macbook scratch
  script (`.dispatch-scratch/usdthb_sentiment_legs.py`, recovered via
  scp). Reads the canonical data dir (`--data`, default experiment
  `data/`): `usd_thb.csv` + `news_sentiment_thb_hist.csv` (GDELT,
  context-only per OPS-2456 — documented in docstring) +
  `news_sentiment_thb.csv` (live lexicon). Computes 2% zigzag legs
  (`--thresh`, `--since`), per-leg sent mean/delta/n + div flags,
  fixed 4-regime rollup (windows from the 2026-12-19 binseg run,
  hardcoded for comparability), lagged daily corr (-2..+2), and the
  GDELT n_headlines volume block.
- Construct seam kept and strengthened: hist and live are never
  averaged — live gets its own leg table + corr block that prints
  "insufficient overlap" until ~30d of history exists (~2027-01
  re-test is one command, no code change).
- `--fresh` flag tops up prices from Yahoo THB=X beyond the csv's
  last date (the scratch's implicit behavior, now opt-in); default
  runs are deterministic on canonical data only.
- `docs/ssot/jobs/lab/2026-12-19-usdthb-sentiment-legs-port.yml` —
  trail entry with verification notes + followups.

## Verification

Ran on tony-dell lab venv (`experiments/gold-thb-usd-causality/.venv`)
against the live data dir, and re-ran the original scratch script on
tony-dell with scratch-identical inputs (macbook's committed
usd_thb.csv ending 2026-12-14 + same Yahoo top-up + canonical
sentiment files — sentiment files verified byte-identical to the
macbook scratch copies).

Result: **every leg row, regime row, lagged corr, and volume stat
matches the scratch run to printed precision.** Two expected diffs,
both from the scratch's Yahoo weekend partial bar (THB=X served a
2026-12-19 bar = Friday's close carried):

1. Last leg ends `2026-12-18` (canonical csv last date) vs scratch's
   `2026-12-19`; all its stats identical (sent_mean +0.042, n=104).
   `--fresh` reproduces the scratch tail exactly (verified).
2. Daily-corr n=1565 vs 1566 — same cause.

Also verified: missing `news_sentiment_thb.csv` degrades cleanly
("live coverage: none", rc=0); empty hist exits with a clear message;
`--fresh`/`--since`/`--thresh`/`--data` all exercised.

Side finding (in the jobs yml followups): tony-dell's uncommitted
usd_thb.csv appends for 12-15..12-18 label sessions ~1 day earlier
than Yahoo's UTC bar labels with ~0.02 close diffs on two rows — the
data/SEAM.md FX dating seam; no pivot moved, but worth a collector
audit if tail-level work continues.

## How to verify

```
ssh tony-dell
cd ~/CascadeProjects/chaba/experiments/gold-thb-usd-causality
.venv/bin/python research/usdthb_sentiment_legs.py
# after merge to master + chaba-repo-sync on tony-dell
```

Done-when status: script committed on the dispatch branch (merges to
master via dispatch close-out — "committed on master" satisfied at
merge); runs against tony-dell data dir (verified live); output
matches the 2026-12-19 scratch run within rounding (verified —
identical to printed precision modulo the documented weekend-bar
date label).

lessons:
- The scratch script lived only on tony-macbook `.dispatch-scratch/`
  — always scp the source artifact off the originating host before
  porting; dispatch worktrees don't contain other hosts' scratch dirs.
- tony-macbook system python has no pandas; the lab venv with pandas
  lives only on tony-dell (`experiments/gold-thb-usd-causality/.venv`)
  — run lab-script verification there via ssh, not locally.
- usd_thb.csv is TRACKED in git (not gitignored like the sentiment
  CSVs) but tony-dell's live copy has uncommitted appends whose FX
  date labels run ~1 day behind Yahoo's UTC bar labels — canonical
  reads are still correct, but scratch scripts that Yahoo-top-up mix
  two dating conventions in the tail.
- For scratch-vs-port verification, reproduce the scratch's exact
  inputs on tony-dell (its stale committed csv + same fetch +
  canonical sentiment) rather than trusting the live data dir to
  match what the scratch session saw.
