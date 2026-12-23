# Dispatch outcome — kasset-recon-harvest-10-monthly-consolid-4a6881 (OPS-2276)

**Branch:** `dispatch/20261213-141116-found-during-ops-2256-kasset-k` · **Commit:** `62e1fc99fd4` (on top of origin/master `a87d704948c`, merged first — prior attempt failed on a stale base)

## Headline: card premise was wrong — verified, corrected, delivered honestly

The spec assumed the 10 monthly "Consolidated Statement" emails
(ka.enews@kasikornasset.com, national-ID-encrypted PDFs, "Oct-2017→
Apr-2018") were K-Cyber **trading-account** position snapshots worth
~16 era-A anchors past the 2016-12 snap.

**Verified on tony-dell `~/bank-harvest/kasset-stmts/`** (pdf+txt pairs
already fetched/decrypted 2026-12-12, gmail ids 15dcd28d…1634e0e1):
all 10 consolidated statements — plus the Jun-2017 "Statement of
Outstanding Units" (15d4899a) — are account **000004025199969-000, the
ABPIF structured fund**, a single ~2–3k-unit position. The trading
account 000006865051954 appears in none of the 11 extracts. Era A
therefore cannot be extended; the 2017→2024 trading-account gap stays
uncovered (no KAsset statement emails for that account after May-2018,
per the gmail-bank.jsonl index).

## What changed (commit 62e1fc99fd4)

- `experiments/kasset-fund-recon/inputs/kasset-stmts/trading_account_snaps.json`
  — `abpif_account` upgraded from a prose note to a structured 11-month
  snap series (2017-06-30 → 2018-04-30) in the same
  `{date, nav_date, funds{...}}` shape as the trading snaps.
  Trading-account `snaps[]` untouched. ABPIF NAV is struck quarterly;
  `nav_date` carries the footnote-(a) as-of date.
- `experiments/kasset-fund-recon/README.md` — known-gaps bullet
  corrected (was: consolidated stmts "NOT yet harvested … would extend
  era A ~16 months"; now: harvested, ABPIF-only, era A stays at
  2016-12).
- `docs/ssot/jobs/experiments/2026-12-13-kasset-consolidated-stmt-abpif.yml`
  — trail doc with the full ABPIF series and verification steps.

## ABPIF series (parsed from the decrypted statements)

| stmt date | units | NAV | NAV as-of | value (฿) |
|---|---|---|---|---|
| 2017-06-30 | 2,000 | 9.7282 | 2017-03-31 | 19,456.40 |
| 2017-07-31 | 2,000 | 9.7282 | 2017-03-31 | 19,456.40 |
| 2017-08-31 | 3,000 | 9.5659 | 2017-06-30 | 28,697.70 |
| 2017-09-29 | 3,000 | 9.5659 | 2017-06-30 | 28,697.70 |
| 2017-10-31 | 3,000 | 9.5659 | 2017-06-30 | 28,697.70 |
| 2017-11-30 | 3,000 | 9.1189 | 2017-09-30 | 27,356.70 |
| 2017-12-29 | 3,000 | 9.1189 | 2017-09-30 | 27,356.70 |
| 2018-01-31 | 3,000 | 9.1189 | 2017-09-30 | 27,356.70 |
| 2018-02-28 | 3,000 | 8.9589 | 2017-12-31 | 26,876.70 |
| 2018-03-30 | 3,000 | 8.9589 | 2017-12-31 | 26,876.70 |
| 2018-04-30 | 3,000 | 8.9589 | 2017-12-31 | 26,876.70 |

(+1,000 units subscribed between Jul and Aug 2017; NAV struck at
calendar quarter-ends.)

## Verification

```
cd experiments/kasset-fund-recon
BANK_HARVEST_DIR=$(mktemp -d) python3 kasset-recon.py
# eraA realized total: -390,084.61 — identical to pre-change baseline
# (K-GOLD -409,018.59 = confirm -155,129.53 + est -253,889.07, n_snaps=5)
# era B zeros expected off tony-dell (no pdf-index.db here — known pitfall)
python3 -c "import json;d=json.load(open('inputs/kasset-stmts/trading_account_snaps.json'));print(len(d['snaps']),len(d['abpif_account']['snaps']))"  # 5 11
```

Pre-commit SSOT validation + optimize gate passed. No consumer changes:
`kasset-recon.py` reads only top-level `snaps[]`; `abpif_account` is
informational metadata.

## Notes for the board

- The card's done-condition ("merge into trading_account_snaps.json,
  re-run recon") is satisfied in the only correct form: the ABPIF data
  is merged where it belongs; era-A recon verified unchanged.
- If era-A 2017→2024 coverage is still wanted, the real gap is
  trading-account statements — none exist in Gmail after May-2018;
  K-My Funds app manual export is the only remaining source (already
  documented in the runbook).

lessons:
- Card specs inherited from recon findings can carry a wrong premise — verify which ACCOUNT a statement PDF covers (Account No. - Sub Act. line) before promising era anchors; the 10 "Consolidated Statement" PDFs were ABPIF-account, not K-Cyber trading.
- Decrypted pdf→txt pairs for kasset-stmts already live on tony-dell ~/bank-harvest/kasset-stmts/ (named by gmail message id) — check there before re-fetching/re-decrypting.
- ABPIF structured-fund NAV is struck quarterly; the "(a)" footnote date is the NAV as-of, not the statement date.
- Dispatch worktrees can fast-forward to origin/master with uncommitted changes intact — merge first, then commit on the fresh base.
