# Dispatch outcome — remainder-of-trading-meta-poli (spec-gap)

Card: `trading-meta-policy-forward-shadow-install-spec-gap` (gen=1 remainder of
`trading-meta-policy-forward-shadow-install`, OPS-3430 scope 1).
Date: 2027-01-01, host: tony-dell (verification ran live on the job host).

## What was delivered

The single uncovered spec item — *"done-when: first real-mark run rc=0 after
January ledger rows exist (or documented reason it has not fired)"* — is
resolved via the **documented-reason** branch, with the timeline corrected.

### Verified live state (tony-dell, 2027-01-01 ~02:00 ICT)

- `meta-policy-forward.timer` — enabled+active; next fire **2027-01-02 08:33
  ICT**; never fired on schedule yet (the 2026-12-31 00:57 run was the
  install-time manual verification, Result=success rc=0).
- `meta-policy-forward-daily.timer` — enabled+active; ran on schedule
  2026-12-31 09:41, Result=success rc=0, next fire 2027-01-01 09:44. Daily-grid
  shadow books already accrue REAL marks (`shadow-meta-{vol-target,dd-breaker,
  cadence-dual-mom}.nav.csv`, 5 marks each through 2026-12-30,
  `state-daily.json last_date=2026-12-30`).
- `set-sector-paper.timer` — next fire 2027-01-02 07:44 ICT.
- No `-oos` ledger exists yet (`~/set-eval/paper/` has no
  `ledger_sector_sector-mom12-oos_*.csv`); monthly runner correctly takes the
  graceful empty-ledger path (`summary.json forward_rows=0`).

### Key finding — earlier Jan-2 estimate was wrong by one month

The `-oos` ledger (`set_sector_paper.py --from 2026-12-14 --tag
sector-mom12-oos`) writes one row per **month-end pair**: `date` = decision
month-end, `earn_month` = the NEXT month-end. A row for decision date D can only
be written once the following month-end's prices exist. The first eligible
decision month-end is **2026-12-31**, whose `earn_month` is the January
month-end (~2027-01-29) — so that row is written by the **2027-02-02**
set-sector-paper run, not 2027-01-02.

Verified empirically: ran `month_ends()` over the live `set.csv` (exec checkout,
ends 2026-12-30; the Dec-31 bar lands in this morning's refresh) — **zero**
eligible oos rows now AND after hypothetically adding the Dec-31 bar, because
Dec-31/Dec-30 is always the last month-end with no successor until January data
accrues. Code path re-checked in `set_sector_paper.py:run()` (loop only emits
pairs `me[k], me[k+1]` with `d >= --from`).

**Expected cadence:** 2027-01-02 both jobs fire and correctly produce
empty-ledger rc=0 (NOT a failure, NOT the first real-mark run) → 2027-02-02
07:44 set-sector-paper writes the first oos row (`date=2026-12-31,
earn_month≈2027-01-29`) → 2027-02-02 ~08:33 meta-policy-forward makes its
**first real-mark run** (shadow-*.nav.csv first rows, `last_decision=2026-12-31`)
→ 2027-03-02 second oos row lands and the first nonzero monthly return is
credited.

### Files changed (dispatch branch)

- `docs/ssot/infrastructure/ssot.jobs.yml` — meta-policy-forward `note:`
  corrected with the verified first-real-mark timing (2027-02-02, not
  2027-01-02). Documentation-only; `jobs-render-drift --repo-only` clean
  (7 ok / 0 fail) — notes are not rendered into units.
- `docs/ssot/jobs/trading/2027-01-01-meta-policy-forward-first-real-mark.yml`
  — NEW job doc: verification evidence, corrected timeline, expected cadence,
  and the exact verify commands for on/after 2027-02-02.
- `docs/ssot/jobs/trading/2026-12-31-meta-policy-forward-jobs-install.yml` —
  added a dated CORRECTION block so its wrong Jan-2 claim can't mislead the
  Feb verification.

Failure coverage for the Feb-2 run needs no new machinery: `emit_run: true` on
both jobs records every run to `~/var/chaba/reports/job-runs.jsonl`, and the
fleet jobs sweep cards failed units — a silent miss surfaces through normal
job-health monitoring.

## How to verify

```
systemctl --user list-timers 'meta-policy-*' 'set-sector-paper*'
cat ~/CascadeProjects/chaba/docs/reports/trading-strategy-eval/meta-policy/forward/summary.json
# after 2027-02-02:
ls ~/set-eval/paper/ledger_sector_sector-mom12-oos_mom12_regime6m*.csv
tail ~/set-eval/meta-policy-forward.log
head ~/CascadeProjects/chaba/docs/reports/trading-strategy-eval/meta-policy/forward/shadow-*.nav.csv
```

spec_coverage:
  - item: "done-when: first real-mark run rc=0 after January ledger rows exist (or documented reason it has not fired)"
    status: done
    note: "Documented-reason branch: verified on tony-dell that January oos ledger rows cannot exist yet — the -oos ledger needs month-end pairs, so the first row (2026-12-31 decision) lands via the 2027-02-02 set-sector-paper run and meta-policy-forward's first real-mark run is 2027-02-02 ~08:33 (earlier Jan-2 estimate corrected in ssot.jobs.yml note + new job doc docs/ssot/jobs/trading/2027-01-01-meta-policy-forward-first-real-mark.yml). Both timers enabled+active; daily books already accruing real marks."

lessons:
  - "Month-end-pair ledgers (set_sector_paper.py) need the NEXT month-end as earn_month — a 'month-end decision' row is only writable one month later; 'the Dec-31 close lands Jan-2' is wrong, it lands Feb-2."
  - "ssot.jobs.yml note: fields are single-quoted YAML scalars — apostrophes inside must be doubled ('') or the file stops parsing; jobs-render-drift catches it immediately."
  - "Spec-gap remainder cards for future-dated done-whens resolve cleanly via the documented-reason branch + a corrected job doc; re-dispatching before the date just regenerates the same finding (spec-gap chain risk)."
