# Dispatch outcome — sector-mom12-ls-paper-ledger (attempt 2)

Card: `sector-mom12-ls-paper-ledger` — wire a forward-only paper ledger
for the sector-mom12-ls candidate now that short-leg expression is
decided.

## What happened

Attempt 1 (dispatch `20261218-153045`, tony-omen) built a standalone
v1-style borrow-aware ledger but merge-swept into conflicts when
sibling card `sector-ls-v2-cover-on-demotion-rule-real-0fca7f`
(OPS-2621) landed the v2 execution-realistic engine + a
borrow-agnostic ledger on master mid-flight. Tony answered the
merge-conflict request: **"resolve — let devin resolve the conflict
and land it"**.

This run performed the semantic merge rather than picking a side:

- `experiments/gold-thb-usd-causality/research/set_sector_ls_v2.py` —
  additive borrow overlay: `baskets()` accepts `cfg["borrow"]`
  ({sym: 'sbl'|'ssf'}); short candidates must be SET100-PIT AND
  borrow-covered; unborrowable names substituted same-sector (the
  existing re-EW across survivors IS the decided substitution);
  zero-survivor groups drop to `uncovered_notional`. `simulate()`
  emits substitutions/uncovered_names/dropped_groups/
  borrow_coverage_raw/uncovered_notional plus
  long/short_holdings + short_routes when `emit_holdings`. All gated —
  `borrow=None` reproduces v2 byte-identically (research CSVs
  unaffected).
- `experiments/gold-thb-usd-causality/live/set_sector_ls_paper.py` —
  rewritten as the **v3 ledger wrapper**: v2 engine + SBL
  2026-12-04 / SSF 2026-12-18 coverage, `rules_hash` per row (rules +
  snapshot sha256), SET buy-hold + EW-all-PIT + sector-mom12 LO gated
  benchmark columns, covers JSON, sensitivity nets (asym 45bp /
  borrow5 / flat50) + eq variants. Output:
  `~/set-eval/paper/ledger_ls_sector-mom12-ls{,-oos}_mom12_regime6m_lsv3.csv`
  on tony-dell.
- `docs/ssot/infrastructure/ssot.jobs.yml` — set-sector-paper: name +
  note document the v3 lane, timeout 10m→15m; exec already carried the
  4 commands (LO full+oos, LS full+oos) from OPS-2621 — kept. SAME job
  id/timer, no new unit → `ssot.audit.hosts.yml` unchanged.
- `systemd/generated/tony_dell/set-sector-paper.{service,timer}` —
  regenerated via `render-jobs.py` (TimeoutStartSec=900, v3
  description).
- `experiments/trading-strategy-eval/strategy-registry.json` —
  sector-mom12-ls `exact_rules.source/pick/cost_model` updated to v3;
  stale "MONTHLY job wiring pending" execution_note replaced with the
  live-ledger note.
- Kept from attempt 1:
  `research/set_ssf_kasikorn_2026-12-18.txt` (124 TFEX SSF underlyings
  — the feasibility session cited the list but never committed it)
  and the borrow-map loading via
  `set_daily_gainer_v2.load_sbl_symbols` (SBL=186 names).
- `docs/ssot/jobs/trading/2026-12-18-sector-mom12-ls-paper-ledger.yml`
  — job record rewritten for the merged reality (v2 supersedes note).

## Merge mechanics worth noting

- `git merge origin/dispatch/20261218-153045-...` produced add/add +
  content conflicts on the 3 expected files; the merge-jobs-yaml union
  driver auto-resolved `set-sector-paper@tony_dell` to the
  merged-in side both times — so after merging the NEW origin/master
  in (51 commits had landed), the driver's "theirs wins" silently
  reverted my ssot.jobs.yml edits; re-applied and committed
  (`b19943d`). Direction matters: merge-sweep merging THIS branch into
  master will take my side for that key.
- Branch also carried unrelated regen drift in
  `docs/ssot/generated/jobs.{con01,idc03}.yml` — merge correctly
  kept master's versions; nothing lost.

## Verification

- `py_compile` clean on both edited Python files.
- Synthetic end-to-end tests (hand-built prep panel, 6 sectors × 2
  stocks, borrow map covering a subset): `baskets()` borrow=None ==
  v2; subset borrow → same-sector substitution records + re-EW
  weights; zero-coverage group → dropped_groups + uncovered_names;
  `borrow_coverage_raw` = pre-substitution SET100∩snapshot share.
  `simulate()` monthly loop emits all extended columns
  (short_notional=0.5 / uncovered_notional=0.5 on a half-covered
  book, short_routes, holdings, daily-accrued borrow_fee).
  Wrapper post-processing replicated standalone: bench_eq/ew_eq,
  lo_* join on (date, earn_month), sensitivity nets ≤ base net.
- `render-jobs.py --check` → OK 517 jobs, 8 hosts.
- Registry JSON validates.
- **Real-data run NOT possible from con01** — set_pit_stocks /
  set.csv / set_pit_sectors.csv are gitignored and live only on
  tony-dell (same constraint as attempt 1). First real execution is
  the job itself.

## Result / first expected run

- Job `set-sector-paper` (tony-dell, 2nd monthly 07:40 ICT,
  persistent) now runs 4 ledger commands. Forward-only oos tag from
  2026-12-14: first eligible rebalance = 2026-12-31, whose row needs
  the Jan-2027 month-end pair → **first ledger row lands on the
  2027-02-02 run** (same convention as sector-mom12-oos).
- Until jobs-units-converge installs the new ExecStart on tony-dell
  (post-merge + chaba-repo-sync), the OPS-2621 lsv2 variant keeps
  running — distinct `_lsv3` filenames mean no clobber either way.
- Post-install dry-run:
  `ssh tony-dell 'cd ~/CascadeProjects/chaba/experiments/gold-thb-usd-causality && .venv/bin/python live/set_sector_ls_paper.py --from 2026-12-14 --tag sector-mom12-ls-oos --regime6m --out /tmp/lsv3-check'`

## Card done-when status

- rules hash recorded: YES (rules_hash column + summary spec).
- cost model incl. borrow financing in schema: YES (long_cost /
  roll_cost / borrow_fee / uptick_pen + sensitivity nets).
- borrow-coverage realism per SBL+SSF snapshot with substitution
  recorded: YES (the card's core ask — master's borrow-agnostic
  version did NOT satisfy this; the merge adds it).
- benchmark columns (LO gated ledger, SET buy-hold): YES (+ EW-all-PIT).
- ledger path + first run date in card comms: posted.
- first ledger rows: NOT YET — impossible pre-merge (data only on
  tony-dell); job verified scheduled + synthetic-verified. First row
  2027-02-02.

lessons:
- merge-jobs-yaml union driver resolves same-key ssot.jobs.yml entries to the MERGED-IN side — after merging origin/master into a dispatch branch it silently reverts your job edits; re-apply before committing, and remember the final branch->master sweep takes YOUR side.
- Dispatch worktrees on con01 have no SET lab data (gitignored panels live only on tony-dell) — ledger jobs can only be synthetic-verified in-worktree; the installed timer is the first real run.
- When a sibling card lands mid-flight on the same files, resolve semantically (overlay the missing requirement onto the newer engine) rather than picking a side — the v2 borrow=None gate kept research reproducibility intact.
