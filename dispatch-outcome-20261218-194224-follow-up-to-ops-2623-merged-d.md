# Dispatch outcome — flat-sleeve paper ledger (gold_thb) on set-sector-paper

Card: `flat-sleeve-paper-ledger-gold-thb-during-f800fe` (OPS-2623 follow-up)
Branch: `dispatch/20261218-194224-follow-up-to-ops-2623-merged-d`

## What changed

- `docs/ssot/infrastructure/ssot.jobs.yml` — `set-sector-paper` job
  (host tony_dell, monthly `*-*-02 07:40`): added a 5th exec leg
  `.venv/bin/python live/set_sector_paper.py --from 2026-12-14
  --tag sector-mom12-flatgold-oos --regime6m --flat-sleeve gold_thb`
  between the LO-oos and LS legs; `name`/`note` updated with ledger
  path, semantics, and install note. Sleeve = `gold_thb` (XAUUSD x
  USDTHB, THB terms — the eval's Calmar winner), verified against
  `load_sleeve` choices in `live/set_sector_paper.py`.
- `systemd/generated/tony_dell/set-sector-paper.{service,timer}` —
  regenerated via `scripts/render-jobs.py --host tony_dell`
  (`--check`: OK 520 jobs, 8 hosts). Only Description + ExecStart
  changed.
- `docs/ssot/jobs/experiments/2026-12-18-flat-gold-paper-ledger.yml` —
  job-record trail.

Commits: `6022ec7a3db` (manifest+units), `487bfbe30b0` (job record).

## Result / verification

- tony-dell exec checkout (`~/CascadeProjects/chaba`) already has
  `--flat-sleeve gold_thb` in `live/set_sector_paper.py` (code merged
  earlier; checkout at a8cf700ad60) and both lab CSVs
  (`xau_usd_spliced.csv`, `usd_thb_extended.csv`) exist in `data/`.
- Exact job command run manually on tony-dell: rc=0,
  `{"tag":"sector-mom12-flatgold-oos","note":"no rows"}` — expected:
  `--from 2026-12-14` needs a post-pilot month-end *pair*; first row
  lands on the ~2027-02-02 fire (same convention as the sibling
  `sector-mom12-oos` / `sector-mom12-ls-oos` legs, which also have no
  files yet). Empty runs write nothing.
- Mechanics verified end-to-end: full-history run
  (`--from 2007-01-01 --flat-sleeve gold_thb --out /tmp/flatcheck-verify`)
  reproduced the eval — +1010.29% / CAGR 12.87% / Sharpe 0.73 /
  maxDD -26.58% over 239 months; `sleeve_w=1.0` on all 102 FLAT months
  incl. the latest (2026-11-30, sleeve_ret +2.57%). Book is currently
  FLAT, so the sleeve engages from the first OOS mark.
- Runtime: the leg costs ~6s (panel load dominates); 15m timeout is
  unaffected.

## Install status / what happens next

- NOT yet installed on tony-dell — by design. jobs-units-converge
  installs committed `systemd/generated/` manifests on its next cycle
  after this branch merges and chaba-repo-sync pulls it. Current
  installed unit still has the 4-leg ExecStart (verified via
  `systemctl --user cat`).
- After install, the 2027-01-02 07:40 fire runs all 5 legs rc=0; the
  flatgold-oos ledger file first appears ~2027-02-02:
  `~/set-eval/paper/ledger_sector_sector-mom12-flatgold-oos_mom12_regime6m_flat-gold_thb.csv`
  + `summary_sector_*.json`.

## How to verify

1. Post-merge: `systemctl --user cat set-sector-paper.service | grep
   flat-sleeve` on tony-dell shows the new leg (after converge).
2. `ssh tony-dell-m2m 'ls ~/set-eval/paper/ | grep flatgold'` — file
   appears after the first row-bearing fire (~2027-02-02).
3. In-sample sanity already done: `/tmp/flatcheck-verify/` on
   tony-dell holds the 239-row verification ledger.

lessons:
- `--from <pilot-date>` OOS legs produce "no rows" (and write NO file)
  until a post-pilot month-end pair exists — first ledger file lands
  ~6 weeks out, not at the next monthly fire. Plan card done-whens
  accordingly.
- `month_ends` = last OBSERVED trading day per month, so the current
  partial month is always the last `me` element and can never be a
  `d` (needs a `dn`) — OOS rows are gated by data availability, not
  the wall clock.
- `set_sector_paper.py` NaN-sleeve fallback is sw=0 literal cash, NOT
  the eval's BoT policy-rate accrual — cash-rate upgrade remains
  unwired (needs BOT tables in data/).
