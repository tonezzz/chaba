# Dispatch outcome — sector-mom12-ls-paper-ledger

Card: `sector-mom12-ls-paper-ledger` · branch `dispatch/20261218-153045-wire-a-forward-only-paper-ledg` · commit `fc1f71b1406` (9 files, +819/-9)

## What changed

Wired a forward-only paper ledger for the `sector-mom12-ls` candidate by
extending the existing monthly `set-sector-paper` job (same timer, same
host) with a third ledger command — no new systemd unit, so
`ssot.audit.hosts.yml` expected_services needed no change.

- **`experiments/gold-thb-usd-causality/live/set_sector_ls_paper.py`** (new,
  528 lines): mark-only monthly LS ledger. Same signal/gate as the eval
  (fine-sector mom12 trailing-12m, top-tercile long / bottom-tercile
  short dollar-neutral, flat when SET trailing-6m ≤ 0) expressed at
  stock level per the DECIDED feasibility expression: a short name is
  borrowable iff it is a SET100-PIT member at rebalance AND appears in
  the Bualuang SBL snapshot (`research/set_sbl_bualuang_2026-12-04.txt`)
  or the TFEX SSF underlying list. Unborrowable names in covered sectors
  are substituted same-sector (weight re-EW'd across that sector's
  borrowable bottom-tercile members, recorded in `substitutions`);
  zero-coverage sectors drop to `dropped_groups`/`uncovered_names`/
  `uncovered_notional` so the book goes slightly net-long — recorded,
  not hidden. ETF fill-in not modeled (no sector-ETF series in lab
  data; memo lists it as residual upside).
- **Cost model** (per row, documented in script docstring + runbook):
  0.15% × stock-level |Δw| per leg turnover + 3.5%/yr borrow carry on
  expressed short notional, monthly accrual. Sensitivity nets per row:
  `net_mo_asym` (short turnover 0.45%), `net_mo_borrow5` (5%/yr borrow),
  `net_mo_flat50` (0.50%/leg turnover). `gross_ideal_mo` keeps the
  eval-convention group-level spread for comparability.
- **Benchmarks per row**: SET buy-hold (`bench_eq`), EW-all-PIT
  (`ew_eq`), and the sector-mom12 LO gated ledger recomputed in-run via
  `set_sector_paper.run` (`lo_ret_mo`/`lo_eq`/`lo_invested`) — identical
  methodology to the live LO ledger.
- **`rules_hash`** (sha256[:16] over frozen rules + both snapshot
  content hashes) on every row; full spec + snapshot hashes in the
  summary JSON — borrow-snapshot staleness is auditable per row.
- **`research/set_ssf_kasikorn_2026-12-18.txt`** (new): 124 SSF
  underlyings re-fetched from kasikornsecurities.com and persisted —
  the feasibility session cited the list but had not committed it.
- **`docs/ssot/infrastructure/ssot.jobs.yml`**: `set-sector-paper` exec
  gains `live/set_sector_ls_paper.py --from 2026-12-18 --tag
  sector-mom12-ls-oos`; timeout 10m→15m for the extra panel load.
  Regenerated `systemd/generated/tony_dell/set-sector-paper.{service,timer}`
  and `docs/ssot/generated/jobs.{con01,idc03}.yml` (the latter two also
  pick up pre-existing catalog drift — canonical renderer output).
- **`strategy-registry.json`**: `sector-mom12-ls` execution_notes now
  records the wired ledger path, cost model, and first-row timing.
- **`docs/ssot/jobs/trading/2026-12-18-sector-mom12-ls-paper-ledger.yml`**
  (new): runbook trail — schema, substitution convention, schedule,
  verification steps, caveats.

## Ledger path + first expected row

`~/set-eval/paper/ledger_sector_sector-mom12-ls-oos_mom12_regime6m.csv`
(+ `summary_...json`) on tony-dell — gitignored runtime dir, same
convention as the LO ledgers. Forward-only `--from 2026-12-18`: the
first eligible rebalance is 2026-12-31 and its row needs the Jan-2027
month-end pair, so the **first row materializes on the 2027-02-02 run**
(07:40 ICT) — same convention as the `sector-mom12-oos` tag. The
2027-01-02 run produces no new OOS row for either ledger.

## Verification done / not done

- Smoke-tested end-to-end on a synthetic 45-symbol/9-sector panel
  (deterministic borrow map, mid-2025 crash for regime-down months):
  18 rows, 9 invested; verified SET100-floor exclusion (SET50-only names
  in the SBL file still substituted, not borrowed), same-sector
  substitution records, zero-coverage sector drop
  (`dropped_groups`+`uncovered_names`+`uncovered_notional=1/3`), borrow
  carry = 0.035/12 × short_notional, flat-month close/reopen turnover
  costs, weight sums, forward-only `--from` filtering, `rules_hash` +
  `lo_*`/`bench` columns populated, net = gross − costs identity.
- Rendered unit diff verified: ExecStart gains the LS command,
  TimeoutStartSec 600→900, same timer OnCalendar.
- **Not done**: no live dry-run — dispatch worktrees lack the gitignored
  lab data (`data/set_pit_stocks/`, `set.csv`, `set_pit_sectors.csv`,
  `set_constituents_pit.csv`) which live only on tony-dell's exec
  checkout. The card has no `auto_done_when` install gate; actual unit
  install happens post-merge via ansible `jobs-units-converge` /
  `render-jobs.py --install`, after which repo-sync brings the new
  ExecStart live. First real row expected 2027-02-02 07:40 ICT; check
  with `ssh tony-dell 'tail -5 ~/set-eval/paper/cron.log; ls
  ~/set-eval/paper/ledger_sector_sector-mom12-ls-oos*'`.

## Caveats

- Borrow snapshots are NOT point-in-time (SBL 2026-12-04, SSF
  2026-12-18 applied to all history) — same optimistic-bound caveat as
  the feasibility study; `rules_hash` makes snapshot identity auditable.
  Refresh both files + bump `rules_version` when lists revise; SEC SBL
  tightening 2027-01-01 may move the 3.5%/yr assumption (memo §Q4).
- Substitution convention is diversified same-sector re-EW (not
  single-name next-best) — the memo notes the signal is sector-level
  and robust to within-sector substitution.

lessons:
- Dispatch worktrees lack gitignored lab data (set_pit_stocks/, set.csv,
  set_pit_sectors.csv, set_constituents_pit.csv) — ledger scripts that
  need them can only be smoke-tested on synthetic panels; the real first
  run happens on tony-dell post-merge.
- The CLI compaction process can commit staged work mid-session under a
  "Compaction summary" message — check `git log` before assuming your
  `git commit` landed; amend the message if the tree is otherwise right.
- set-sector-paper already multiplexes ledgers via sequential exec
  commands in one job — extending exec + timeout is cheaper than a
  sibling unit (no expected_services/audit churn).
- Borrow-aware ledgers need BOTH a PIT-membership floor (SET100 at
  rebalance) and a borrow-route list (SBL/SSF); union the routes but
  keep the floor — SBL file alone contains SET50 names that aren't
  borrowable in this expression.
