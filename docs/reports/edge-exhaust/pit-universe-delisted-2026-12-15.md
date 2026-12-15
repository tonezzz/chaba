# PIT universe — delisted-name coverage audit + residual survivorship bound (2026-12-15)

Follow-on to `vi-th-pit-book-2026-12-15` (OPS-2543). That study's PIT leg could only *score* names Yahoo still serves fundamentals for; candidates that later delisted have prices in `set_pit_stocks` but no Yahoo timeseries, so they were silently excluded from both the book picks and the EW benchmark — making the reported survivorship bound a **lower bound**. This report (a) audits what delisted-price/fundamentals sources are actually obtainable, (b) since fundamentals for the dark cohort are NOT obtainable today, quantifies the residual bias analytically from the real price paths (`scripts/vi-th-pit-universe-delisted.py` → `pit-universe-delisted-2026-12-15.json`), and (c) states the bound as a range.

## 1. Source audit — what is obtainable

| source | prices for delisted | fundamentals for delisted | verdict |
|---|---|---|---|
| `set_pit_stocks` (siamchart EOD archive, already in use) | YES — daily zips cover every security; series end at delisting | n/a | prices fully covered for all 44 sector-file "Delisted" names that were ever SET50/100 members in-window |
| Yahoo (`vi-backtest` fetchers) | NO for pre-~mid-2026 delistings; YES for 2026 delistings (TTCL, MILL, SAM, THRE still return data) | same | 12 candidate names return **zero** datapoints (verified 2026-12-15) |
| SET website API (`/api/set/news/search`, filings) + `weblink.set.or.th` zips | — | would be YES *if reachable* — the repo's filings pipeline (`enum_set_filings.py`/`fetch_set_filings_backfill.py`/`parse_set_filings_xlsx.py`) parses quarterly FS XLSX into `xlsx_panel` | **BLOCKED**: Incapsula returns 403 on `www.set.or.th` even via the repo's headed-Chrome-under-xvfb technique that worked 2026-12-13 (IP likely flagged after the backfill runs). Also the news search has a rolling ~5y window, so pre-2021 filings are unreachable via search regardless |
| Local caches (`data/set50_factsheets/`) | — | only **52 current tickers** (SET50+MAI) in `xlsx_panel_v6`/`filing_urls_pre2023`/`news_index_pre2023` | no delisted coverage |
| data.go.th (CKAN) | — | only SEC aggregate market stats (`STAT_SET_TH.csv` etc. via dividend.sec.or.th) — no per-company prices or FS | not usable |
| settrade (`api.settrade.com`, `investor.settrade.com`) | — | — | Incapsula 403 / connection failure |
| stooq | — | — | JS proof-of-work wall; no SET coverage anyway |
| Wayback Machine | — | no company-profile snapshots for delisted tickers (checked MAKRO) | not usable |
| MAI PIT turnover/membership | — | `set_constituents_pit.csv` covers SET50+SET100 only; `set_index_reviews/rosters.jsonl` has no MAI rosters; no MAI price files in `set_pit_stocks` (index series only) | **no PIT source exists** — MAI leg not feasible (task item 4) |

**Bottom line of audit:** prices for delisted names are already fully covered; fundamentals are not obtainable from any reachable source today. → analytical-bound branch (task item 3).

## 2. The dark cohort

12 union-candidate symbols have a Yahoo timeseries cache with **zero datapoints** (all other 137 union names fetch fine — re-verified 2026-12-15):

`BPP, BSRC, DIF, DTAC, ESSO, INTUCH, KEX, MAKRO, SABUY, STARK, STEC, THCOM`

(DIF is a current80 name with no Yahoo data at all — unscorable in *both* legs; noted for completeness.)

- Exposure: **67 of 1,872 candidate-quarters = 3.6%** (mean 3.5% per quarter, 0–9 names of ~105 candidates).
- These are mostly large-cap index members removed by M&A/delisting, not just distress cases — but outcomes split both ways (below).

Per-name results while they were PIT candidates (mean quarterly raw-close return; terminal = last close vs ~120d prior):

| sym | cand-qtrs | mean qtr ret | last raw | terminal Δ (~120d) |
|---|---|---|---|---|
| DTAC | 4 | +4.2% | 2023-02-17 | +14% (M&A) |
| INTUCH | 12 | +1.9% | 2025-03-20 | −17% |
| MAKRO | 5 | +0.9% | 2023-06-20 | −11% (M&A) |
| STEC | 5 | +3.3% | 2024-10-28 | −28% |
| ESSO | 7 | −2.8% | 2023-11-17 | −3% |
| THCOM | 9 | −3.5% | 2026-09-25 | −13% |
| BPP | 1 | +0.7% | 2026-07-16 | −2% |
| BSRC | 5 | −15.2% | 2025-12-11 | −36% |
| SABUY | 9 | −20.7% | 2025-05-22 | −36% |
| KEX | 5 | −20.9% | 2025-10-14 | −64% |
| STARK | 5 | −29.5% | 2024-09-02 | −50% |

## 3. Bench correction (determinate — no scoring needed)

`bench_all` = EW of **all** priced candidates per quarter (scored + unscorable, freeze-at-last-close convention identical to the sim). Proxy check: `bench_excl` (candidates − unscorable) compounds to **−25.70%** vs reported bench **−25.59%** — the unscorable cohort is the only material gap.

| bench | total ret |
|---|---|
| reported (scored only) | −25.6% |
| all priced candidates (true PIT bench) | **−27.6%** |
| **bench bias** | **−2.0pp** (true bench worse → reported excess understated ~2pp) |

Worst delisting quarters for the cohort: 2023-03→06 −24.4%, 2024-04→07 −27.4%, 2025-01→03 −20.5%.

## 4. Book contamination scenarios

Reported picks can't include unscorable names. Scenarios per quarter (while unscorable candidates exist): unscorable picks replace scored picks at share **f** = n_unsc/n_cand (expected), **2f** capped (stress), or **min(k, n_unsc)/k** — every unscorable candidate picked (worst, the true upper bound). Costs/turnover second-order (≤ ~9 names of ~7–20 picks, ≤14 of 18 quarters).

| scorer | book reported | book expected | book stress | book worst | excess vs bench_all (rep→exp→stress→worst) |
|---|---|---|---|---|---|
| v1abs | −22.2% | −23.4% | −24.7% | −31.8% | +3.4% → +4.2% → +2.9% → −4.2% |
| rank | +7.2% | +4.2% | +1.2% | −42.2% | +32.8% → +31.8% → +28.8% → −14.6% |

## 5. Updated survivorship bound (bound = current80 excess − PIT excess)

| scorer | reported (lower bound) | expected | stress | worst |
|---|---|---|---|---|
| v1abs | +16.2pp | +15.4pp | +16.6pp | +23.8pp |
| rank | −19.4pp | −18.3pp | −15.3pp | +28.0pp |

## Verdict

- The dark cohort is small (3.6% of candidate-quarters) and its bench drag is determinate: the honest PIT bench is **2.0pp worse** than reported, which *raises* measured excess by ~2pp.
- Book-side contamination under the expected pick-share costs **~1.2pp (v1abs) / ~3.0pp (rank)** of total book return — roughly cancelling the bench gain. Under the stress scenario the net moves <1pp.
- **Residual bound as a range:** the reported point estimates were already close to the expected-truth values; the true survivorship bias on excess is bounded at roughly **v1abs: 15–24pp, rank: −18 to +28pp** across all scenarios — i.e. the measured bound was a lower bound, but the plausible residual is only ~1–3pp of excess, not tens of pp. Only the adversarial worst case (every delisted candidate picked every quarter — impossible in practice since they were ≤9 of ~105 names) moves the bound materially.
- Deeper unmeasurable layers remain and are documented, not quantified: names delisted before the siamchart archive / never in `set_pit_stocks` (7 sector-file "Delisted" names — all last index members 2005–2007, immaterial for the 2022+ window), and the **entire MAI market** (no PIT roster or prices — task item 4 not feasible with existing sources).

## Caveats

- Freeze-at-last-close means post-delist terminal losses beyond the last traded close are NOT in the data (measured terminal Δs of −2%…−64% are pre-freeze); true delisting losses could be worse, biasing `bench_all`/`r_unsc` upward → the range's upper side is if anything optimistic.
- Rank-scorer picks would reshuffle if unscorable names had scores (percentile ranks shift); second-order, unquantified.
- `bench_all` uses raw closes like the sim (no dividends) — consistent with reported numbers.
- SET API block is dated 2026-12-15; if Incapsula unblocks, `enum_set_filings.py` could be re-run for the 12 dark tickers to convert this from a bound into a re-run — the script is ready (`--tickers`).
