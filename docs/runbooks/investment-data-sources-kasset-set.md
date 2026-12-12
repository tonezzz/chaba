# Investment data sources: KAsset + SET/TSD (export runbook)

**Card:** `investment-data-sources-kasset-set-tdd` (OPS-2072)  
**Scope (owner answer):** export-runbook (manual exports).  
**Repo/host:** chaba / tony-dell.  
**Related:** `docs/ssot/jobs/lab/2026-12-09-thai-assets-data-integration.yml` (automated KAsset NAV + SET index collectors already run via `thai-assets-lab`).

## What this covers (and what it does not)

| Source | What it is | API? | This runbook |
|---|---|---|---|
| KAsset (Kasikorn Asset Management) | Your fund account (K-My Funds app / K-Cyber Invest web): mutual-fund + provident-fund transactions, per-year allocated history, e-slips, statements (email). Includes gold funds such as K-Gold series. | No public API. | Manual export -> normalize to JSONL. |
| SET/TSD e-Service (Investor Portal / WISET) | **Personal** securities-holding confirmations / portfolio records. | No public bulk API for personal records. | Manual export -> normalize to JSONL. |
| SET market-data API | Market feed (quotes/trades) — paid/product decision, not personal holdings. | Paid / separate product. | **Out of scope** (export-runbook only). |

Automated market/NAV series (already in lab): `experiments/gold-thb-usd-causality/live/fetch_funds.py` pulls KAsset fund NAV pages, SET index EOD zips (siamchart), and SET foreign-investor monthly trading stats (`setmktstat` source → `data/set-foreign-trade.csv`, Million Baht, Jan-1995→present). This runbook is for **personal account exports** that cannot be fetched automatically.

## 1) KAsset (K-My Funds / K-Cyber Invest) — manual export

1. Sign in to **K-My Funds** app or **K-Cyber Invest** (web).
2. Export the record you need:
   - Transactions / statement: prefer CSV or Excel export when available; otherwise PDF/e-slip (keep original).
   - Per-year allocated history: export by year.
   - Gold funds (e.g. K-Gold series): include fund name/code, date, transaction type, units, NAV, amount (THB), fees.
3. Save raw exports under (tony-dell, not committed):
   - `~/gold-eval/imports/kasset/raw/<YYYY-MM-DD>/...`
4. Normalize to canonical JSONL:
   ```bash
   cd ~/CascadeProjects/chaba
   python3 scripts/lab/kasset_set_ingest.py kasset \
     --input ~/gold-eval/imports/kasset/raw/<file>.csv \
     --out   ~/gold-eval/imports/kasset/normalized/kasset-transactions.jsonl
   ```
5. Verify:
   ```bash
   python3 scripts/lab/kasset_set_ingest.py validate \
     --kind kasset --input ~/gold-eval/imports/kasset/normalized/kasset-transactions.jsonl
   ```

### Canonical KAsset transaction fields (JSONL, one row per transaction)

Required: `date` (ISO `YYYY-MM-DD`), `source` (`kasset`), `account`/`fund` (string), `tx_type`, `amount_thb` (number or null), `units` (number or null), `nav` (number or null), `currency` (`THB`), `raw` (original row map).

## 2) SET/TSD e-Service — personal holdings export

1. Sign in to **TSD e-Service Investor Portal** (WISET app / set.or.th e-Service).
2. Export securities holding confirmation / portfolio statement (CSV/XLSX if offered; otherwise keep PDF).
3. Save raw exports under (tony-dell, not committed):
   - `~/gold-eval/imports/set-tsd/raw/<YYYY-MM-DD>/...`
4. Normalize:
   ```bash
   python3 scripts/lab/kasset_set_ingest.py set-tsd \
     --input ~/gold-eval/imports/set-tsd/raw/<file>.csv \
     --out   ~/gold-eval/imports/set-tsd/normalized/set-tsd-holdings.jsonl
   ```
5. Verify:
   ```bash
   python3 scripts/lab/kasset_set_ingest.py validate \
     --kind set-tsd --input ~/gold-eval/imports/set-tsd/normalized/set-tsd-holdings.jsonl
   ```

### Canonical SET/TSD holding fields

Required: `date` (ISO), `source` (`set_tsd`), `symbol`, `security_name`, `quantity` (number or null), `price` (number or null), `value_thb` (number or null), `currency` (`THB`), `raw`.

## 3) Storage / hygiene

- Raw exports may contain personal financial data: keep under `~/gold-eval/imports/` (local, not git). Do **not** commit raw exports.
- Normalized JSONL may also be personal; default to local only. If a sanitized sample is needed for tests, redact account numbers/names and commit only the sample.
- Provenance: keep the original filename + export date in `raw`.

## 4) Tests (TDD contract)

```bash
cd ~/CascadeProjects/chaba
pytest -q tests/test_kasset_set_ingest.py
```

Tests cover the normalization contract (header mapping, ISO date parsing, numeric parsing, required fields, JSONL round-trip) using small synthetic fixtures (no real personal data).
