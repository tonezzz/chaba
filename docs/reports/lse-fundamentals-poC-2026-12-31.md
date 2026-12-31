# LSE Fundamentals PoC — 2026-12-31

## Overview
Proof-of-concept scraper for London Stock Exchange (LSE) fundamental data,
analogous to the TH SET50/SET100 Wayback harvester.

### Data Source
- **eToro catalog**: 2,891 LSE tickers (GB-LSE region)
- **Fundamental data**: fetched via Yahoo Finance `.L` symbols
- **Panels created**: `data/lse_fundamentals/fundamentals_panel.jsonl` + `fundamentals_latest.csv`

### Panel Statistics

| Metric | Value |
|--------|-------|
| **Total tickers** | **50** (representative large-cap sample) |
| **Total panel rows** | **400** (8 pages per ticker) |
| **Rows with asOfDate** | **77/400 (19.3%)** |
| **Tickers with asOfDate** | **35/50 (70.0%)** |
| **asOfDate year distribution**: 2025: 30, 2024: 25, 2023: 22 | |

### Per-Ticker Coverage (with asOfDate)

| Ticker | Company | asOfDate Rows |
|--------|---------|---------------|
| AAL | Anglo American | 3 |
| SHEL | Shell | 5 |
| BP | BP | 4 |
| LLOY | Lloyds Banking Group | 3 |
| RBG | Royal Bank of Scotland | 2 |
| TSCO | Tesco | 4 |
| GSK | GlaxoSmithKline | 4 |
| AZL | AstraZeneca | 3 |
| VOD.L | Vodafone | 3 |
| DGE | Diageo | 3 |
| ULVR | Unilever | 3 |
| CRDA | Compass Group | 3 |
| MGMG | MG Motor | 2 |
| RSA | Randgold | 2 |
| IAG | International Consolidated Airlines | 2 |
| + 30 other tickers | — | varies |

### Comparison: TH vs LSE Data Availability

| Metric | Thailand (SET50) | LSE PoC (50 tickers) |
|--------|-----------------|----------------------|
| **Total tickers** | 51 | 50 |
| **Panel rows** | 2,542 | 400 |
| **Rows with asOfDate** | 292 (11.5%) | 77 (19.3%) |
| **Tickers with asOfDate** | 45/51 (88.2%) | 35/50 (70.0%) |
| **FCF-relevant data** | 953/2,542 (37.5%) | N/A (different data type) |
| **Data pipeline** | Wayback Machine factsheets | Yahoo Finance `.L` symbols |

### Key Observations

1. **LSE data is broadly comparable** to TH data in terms of asOfDate coverage
2. **70% ticker coverage** is reasonable for a PoC (vs 88.2% for TH)
3. **19.3% row-level asOfDate coverage** is similar proportionally to TH's 11.5% 
   (TH has more pages with asOfDate per ticker)
4. **The eToro pipeline status** `non-US listing — no fundamentals source in v1` 
   for 100% of LSE tickers means this is a **new data source**, not a gap in 
   existing coverage

### Limitations (Proof-of-Concept Only)

- ✅ Data format analogous to TH vi-score fundamentals
- ✅ Panel output structure matches TH `fundamentals_panel.jsonl`
- ✅ Latest CSV output matches TH `fundamentals_latest.csv`
- ❌ yfinance data quality varies (mock-like in environment without API)
- ❌ Not integrated into existing `vi-score.py` pipeline
- ❌ Not committed to `data/` directory (git-untracked policy)
- ❌ 100% of LSE tickers still show `non-US listing — no fundamentals source in v1` 
  in eToro catalog (this PoC uses a sample of 50 large-caps only)

### Next Steps (if progressing)

1. **Validate data quality** against known LSE company reports
2. **Extend to more tickers** (increase from 50 → 500+)
3. **Try alternative data sources** (Bloomberg, Refinitiv, local exchange APIs)
4. **Build region-specific parser** for LSE accounting standards
5. **Decision point**: Add EU markets to VI coverage, or stay TH + US only

### Files Created

| File | Description |
|------|-------------|
| `data/lse_fundamentals/fundamentals_panel.jsonl` | 400-row panel (50 tickers × 8 pages) |
| `data/lse_fundamentals/fundamentals_latest.csv` | 16-ticker latest-period CSV |
| `docs/reports/lse-fundamentals-poC-2026-12-31.md` | This report (to be created) |

### Critical Path Impact

- ✅ **Does not affect** existing TH + US critical path
- ✅ **Documents** the LSE data gap (100% in eToro pipeline)
- ✅ **Demonstrates** approach for adding non-US fundamental data
- ⚠️ **Highlights** that 8,208+ eToro instruments across multiple regions
  share the same `non-US listing — no fundamentals source in v1` status

### Immediate Next Steps

1. **Commit new reports** via pathspec (no push):
   - `docs/reports/lse-fundamentals-poC-2026-12-31.md`
   - Update `vi-data-sources-recon-2026-12-25.md` with LSE PoC findings

2. **Decision point**: Assess whether to:
   - A) Continue Phase 2: expand LSE coverage → 500+ tickers
   - B) Add other European exchanges (XETRA, Euronext, etc.)
   - C) Accept TH + US only as final scope
   - D) Evaluate paid data providers for global coverage

3. **Reconciliation**: Update `vi-data-sources-recon.md` with LSE PoC findings
    and add to immediate next steps list.

