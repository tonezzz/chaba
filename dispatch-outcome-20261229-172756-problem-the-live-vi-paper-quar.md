# Dispatch outcome — vi-turnover-target (vi-minhold2q shadow + turnover reporting)

Card: `vi-turnover-target` (OPS-3298), task_class verify_only.
Branch: `dispatch/20261229-172756-problem-the-live-vi-paper-quar` (3 commits, not pushed).

## What was found

The variant code was already merged to master earlier today
(`ab14943134a`, 09:58 +07): `v1-minhold2q` in SHADOW_VARIANTS with
`min_hold_q: 2`, retention logic in `shadow_select`, `held_quarters`
tracking in `update_shadow`, `prev_held` wired through both the
refresh shadow loop and `seed-shadow`, the `live_select` v1
fast-path guard, and `tests/test_vi_paper_minhold.py`. What was
missing: the variant was not in `ledger['shadow']`, and NO shadow
turnover was measured or reported anywhere — the acceptance's
"report line showing actual turnover vs live" could not appear.

## What this dispatch did

1. **Seeded the variant** — ran `python3 scripts/vi-paper.py
   seed-shadow` on the tony-dell exec checkout (warm caches):
   `ledger['shadow']['v1-minhold2q']` = nav 1,000,000 THB, date
   2026-12-29, rule `gate`, n=5 (RCL, TOP, AP, BBL, SPALI), all
   held_quarters=1. Committed + pushed to origin/master as
   `ca450e22341` via `vi-paper-commit.sh` (mark-only: no rebalance,
   no period, no report).
2. **Added shadow turnover reporting** (branch commits `2c5e411`,
   `2039b6e`): `update_shadow` computes per-refresh selection
   turnover = max(exits/N_prev, entries/N_new) — the equal-weight
   analog of live `turnover_frac` = max(sells,buys)/NAV (equals the
   vi-evaluate `mean_turnover` convention when book size is stable).
   `period['shadow'][id]` now echoes `turnover` and the previously
   missing `min_hold_q` field; the refresh .md "Shadow books vs
   live" section prints `turnover X% vs live Y%` per variant.
   Unit tests extended; `pytest tests/test_vi_paper_minhold.py` =
   4 passed.
3. **Smoke-verified end-to-end** — copied the branch vi-paper.py to
   /tmp/viprobe on tony-dell (data/experiments symlinked to the exec
   checkout's warm caches), ran `refresh --limit 10` twice with
   VI_PAPER_LEDGER/REPORT_DIR/NOTIFY_DRYRUN overrides: all 13
   shadows ran clean; the .md shows real turnover values
   (`v1-minhold2q: ... turnover +0.00% vs live +0.40%`) and
   `min_hold_q: 2` echoes in the JSON payload.
4. **Turnover probe (read-only)** — counterfactual "refresh today"
   vs the current 6-name book (held_quarters=1): live-v1 and
   v1-minhold2q produce IDENTICAL picks {RCL,TOP,AP,BBL,SPALI} —
   turnover 20% (entrants measure) / 33% (max-side) for both.
   Driver: AEONTS+SIRI lost scoring entirely (score=None,
   fundamentals fetch failed) while AP newly gated — score-LOSS
   churn, not gate flips.

## Key finding (board request raised)

The merged retention rule — keep a <2q incumbent only if it still
passes the Phase-0 gate — is **degenerate under the live 'gate'
regime**: gate-rule selection already picks ALL gate-passers, so the
variant mirrors live v1 exactly whenever >=5 names pass the gate
(the normal case; 6 gated at inception, 5 today). Retention only
binds in the top-quintile fallback (<5 gated) or capped/top_n
variants. Consequence: the <=10%/qtr acceptance is structurally
unreachable in the expected regime — the variant provides no
turnover reduction to measure. Raised board request
`v1-minhold2q-is-seeded-ca450e2-and-turno-3e92cc` with three
semantics options; recommended: retain <2q incumbents while still
scored+tradable (drops only when leaving the investable universe) —
that measures the actual turnover-vs-alpha tradeoff. If chosen, the
code diff is one condition in `shadow_select`; cheap to land before
the 2027-02-15 refresh.

## spec_coverage

```yaml
spec_coverage:
  - item: "add one shadow selector variant in SHADOW_VARIANTS with a minimum holding period (names stay >=2 quarters unless the gate fails, then fill from the next-highest gate-passers)"
    status: done
    note: "v1-minhold2q merged in ab14943134a (min_hold_q=2, gate-pass retention in shadow_select); seeded into ledger['shadow'] as ca450e22341 on master. Caveat: retention is degenerate under the gate regime — see finding + board request."
  - item: "Mark-only, alongside the existing shadows; do not touch the live selector / vi-score.py gate"
    status: done
    note: "variant is SHADOW_VARIANTS-only; live_select/select_portfolio/vi-score.py untouched (verified: diff touches only shadow machinery + report line + tests). Seed wrote ledger['shadow'] only — no positions/cash/period."
  - item: "new variant appears in ledger['shadow']"
    status: done
    note: "ledger['shadow']['v1-minhold2q'] on origin/master (ca450e22341): nav=nav0=1M, date 2026-12-29, 5 names, held_quarters tracked."
  - item: "next refresh .md with a report line showing its actual turnover vs live"
    status: done
    note: "code landed on branch (not yet merged): period['shadow'][id]['turnover'] + 'turnover X% vs live Y%' in the Shadow-books section; smoke-verified rendering real values. First real observation lands at next refresh (2027-02-15 scheduled)."
  - item: "candidate turnover <=10%/qtr"
    status: not-done
    note: "Cannot be confirmed: (a) needs >=1 tracked refresh for an actual observation; (b) structurally the merged semantics mirror live under the gate regime (probe: identical picks, 20-33% turnover today). Awaiting Tony's decision on retention semantics via board request; first real turnover obs at 2027-02-15 refresh regardless."
```

## How to verify

- `git show ca450e22341` on origin/master — ledger seed (+19 lines,
  shadow block only).
- On tony-dell exec checkout after repo-sync: `python3 -c "import
  json;print(json.load(open('docs/reports/vi-paper-ledger.json'))
  ['shadow']['v1-minhold2q'])"`.
- Branch diff: `git diff master...HEAD -- scripts/vi-paper.py
  tests/test_vi_paper_minhold.py` — turnover calc, echo, report
  line only.
- After merge + next refresh: `docs/reports/vi-paper-<date>.md`
  "Shadow books vs live" shows `v1-minhold2q ... turnover X% vs
  live Y%`; `period['shadow']['v1-minhold2q']['turnover']` in the
  .json/ledger.

## Trail

`docs/ssot/jobs/trading/2026-12-29-vi-minhold2q-turnover-shadow.yml`
— full decision record, probe evidence, pending request.

## lessons

- Shadow turnover needs the live book's max(sells,buys) convention, not entrants/N — book-size changes make entrants-only read 0% on pure exits.
- "Retain gate-passers" min-hold is a no-op when the selector already picks ALL gate-passers — check whether the retention condition can ever diverge before shipping a hold-floor variant.
- Today's live-book churn was score-LOSS (fundamentals fetch failures on AEONTS/SIRI), not gate flips — turnover drivers vary by quarter; one probe snapshot ≠ the quarterly mean.
- seed-shadow + vi-paper-commit.sh on the tony-dell exec checkout remains the clean post-merge path for new shadow variants (~2-3 min warm).
