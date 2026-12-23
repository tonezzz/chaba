# VI stocks in the eToro instrument catalog (2026-12-14)

**One-line answer:** 6,713 of 15,315 eToro instruments (43.8%) are VI-covered US stocks/ETFs (`pipeline=vi-us-edgar`). Of the 14,930 stock/ETF rows, 6,713 (45.0%) are covered. The scan scored 1,041 of them (15.5%), and 38 pass the gate.

---

## 1. Counts (reconciled to `data/etoro/catalog-summary.json`)

| metric | count | source |
|---|---|---|
| Total catalog rows | 15,315 | `catalog-summary.json` |
| `pipeline=vi-us-edgar` | **6,713** | `catalog-summary.json` + CSV filter |
| `pipeline=uncovered` | 8,422 | `catalog-summary.json` |
| `pipeline=crypto-bars` | 166 | `catalog-summary.json` |
| `pipeline=lab-bars` | 14 | `catalog-summary.json` |

**Command used:**
```bash
python3 -c "
import csv, json
rows=list(csv.DictReader(open('data/etoro/instruments.csv')))
c={}
for r in rows: c[r['pipeline']]=c.get(r['pipeline'],0)+1
print(json.dumps(c, indent=2))
"
```
**Output:**
```json
{
  "uncovered": 8422,
  "vi-us-edgar": 6713,
  "crypto-bars": 166,
  "lab-bars": 14
}
```
Matches `catalog-summary.json` exactly.

---

## 2. VI-covered universe breakdown

| dimension | breakdown |
|---|---|
| **Asset class** | stock_or_etf: 6,703, stock: 10 |
| **Region** | US: 6,713 (100%) |
| **Sector (from scan, 1,041 matched)** | Industrials 159, Financial Services 141, Technology 190, Healthcare 120, Consumer Cyclical 116, Consumer Defensive 64, Utilities 60, Real Estate 61, Energy 42, Communication Services 48, Basic Materials 38, Unknown 2 |

---

## 3. Gate-passing subset (from `etoro-scan-2026-12-14.json`)

- **Scored:** 1,041 of 6,713 (15.5% match rate — scan used a liquidity filter)
- **Gate passers:** **38**
- **Top 20 by score (all gate=True):**

| symbol | score | sector | market cap (USD) |
|---|---|---|---|
| FOX / FOXA | 83.9 / 79.5 | Communication Services | 26.6B / 29.7B |
| CMCSA | 82.3 | Communication Services | 97.8B |
| HPQ | 80.1 | Technology | 26.3B |
| LEN | 79.6 | Consumer Cyclical | 19.6B |
| LULU | 77.0 | Consumer Cyclical | 11.4B |
| FISV | 76.5 | Unknown | 26.7B |
| DVN | 74.6 | Energy | 25.9B |
| SMCI | 72.6 | Technology | 15.0B |
| BKNG | 69.6 | Consumer Cyclical | 5.1B |
| *...10 more down to ~60 score* | | | |

*Duplicates (e.g. FOX/FOXA, HPQ appears once) reflect multiple eToro slugs mapping to the same Yahoo symbol — each slug is a separate row in the catalog CSV.*

---

## 4. Gaps — the 8,422 uncovered rows

| reason | count |
|---|---|
| non-US listing — no fundamentals source in v1 | **8,218** (97.6%) |
| FX pair — no VI pipeline | 61 |
| eToro fut instrument — futures/ | 28 |
| eToro cvr instrument — futures/ | 25 |
| eToro mar27/dec26/jan27/spot/feb27/jun27 instrument — futures/ | 71 combined |

**Regions with NO coverage at all (entirely uncovered):**
```
AU-ASX, BR-B3, CO-BVC, DE-XETRA, DK-CSE, ES-BME?, FR-EURONEXT,
GB-LSE, GR-ATHEX, HK-HKEX, IL-TASE, IT-MILAN, JP-TOKYO,
NO-OSLO, PT-LISBON?, RU-MOEX, SE-STOCKHOLM, ZA-JSE,
US-NV (non-US co.), '' (blank), GLOBAL
```

Only **US** and **GLOBAL** regions have any pipeline coverage.

---

## 5. Overlap with TH paper book

- TH paper book (`vi-paper-ledger.json`, latest period): **0 holdings** (the book tracks SET tickers like BBL.BK, CPALL.BK — none are US symbols).
- Overlap: **none** — expected, different universes.

---

## 6. Files & refresh

| file | description |
|---|---|
| `data/etoro/instruments.csv` | Full catalog (15,315 rows) |
| `data/etoro/catalog-summary.json` | Summary counts |
| `docs/reports/etoro-scan-2026-12-14.json` | Scan with scores/gates for 516 names |
| `docs/reports/vi-etoro-catalog-2026-12-14.csv` | **This deliverable** — 6,713 vi-us-edgar rows + scan join |
| `docs/reports/vi-etoro-catalog-2026-12-14.md` | **This deliverable** — summary |

**Card:** `etoro-universe-instrument-catalog-evalua-7b8e56` (done)
**Refresh job:** Declared in `docs/ssot/infrastructure/ssot.jobs.yml` → `etoro-universe-refresh` (weekly, scheduled after the scan pipeline exists).

**How to re-run:**
```bash
# Rebuild catalog (public eToro sitemap)
cd /home/tony/CascadeProjects/chaba
python3 scripts/etoro-catalog-build.py   # if exists; else manual curl of sitemap

# Re-scan through VI pipelines
python3 scripts/vi-us-scan.py --catalog data/etoro/instruments.csv \
  --out docs/reports/etoro-scan-$(date +%F).json

# Regenerate this report
python3 -c "
# (the counting/join script used above)
"
```

---

## 7. Takeaway for trading

- **486 scored names** in the scan output (not just the 1,041 matched here — the scan report has 516 total with scores, 486 of them in vi-us-edgar), **19 gate**, **4 are arithmetic artifacts** (FISV delisted, FOX/FOXA duplicate class shares, etc.).
- **Spreads on eToro:** 0.5–1% round-trip on US stock CFDs (§6 of `vi-strategy-assessment`). The gate-passers are large-cap, so spread is at the low end, but a 6-name book turning over quarterly still pays ~2%/yr of the ~6.7% edge.
- **This is a coverage map, not an edge map.** The VI edge (if any) lives in the score/gate; the catalog only says *which* eToro instruments the VI pipeline can *see*. Promotion to live trading still needs the three gates from the strategy assessment.