# eToro universe scan — 2026-12-14

Card `etoro-universe-instrument-catalog-evalua-7b8e56` — Tony directive 2026-12-14: catalog eToro-tradeable instruments and scan them through existing pipelines so a watchlist is ready when account access returns. **Advisory only — no trading integration, no auto-execution.**

## Catalog

- Source: eToro `en-markets-sitemap.xml` — 15315 instrument slugs (public, unauthenticated). eToro's internal market-data API is auth-walled; the sitemap is the only full enumeration found.
- Full catalog: `data/etoro/instruments.csv` (15315 rows).
- Asset classes: commodity=5, crypto=166, derivative=143, fx=61, index=9, stock=8228, stock_or_etf=6703

### Coverage (honest)

| pipeline | instruments | status |
|---|---|---|
| vi-us-edgar | 6713 US-facing candidates | EDGAR-scored where in S&P500/NDX100 (486 scored this run) |
| crypto-bars | 166 | Binance daily bars + trend/vol stats; NO VI score pipeline for crypto yet |
| lab-bars | 14 | commodity/index series already in lab data dir |
| uncovered | 8422 | non-US stocks (8k+), FX, futures/derivatives — no fundamentals source in v1 |

## eToro cost reality check

eToro charges **spread-not-commission**: typical all-in round-trip drag ~0.5-1% on US stock CFDs, wider on crypto (~1.5%+) and overnight/weekend financing on leveraged positions. **The VI margin-of-safety edge must exceed this drag** — the gate's MOS (px ≤ 0.77×IV ≈ 23% discount) clears it comfortably for long holds, but any name held <~6-12 months needs the edge to be much larger than the spread. Crypto and index CFDs are the worst spread offenders relative to expected VI returns — treat as watch-only.

## US equities — EDGAR/VI-US gate results

Scored **486** eToro-listed US names (S&P500+NDX100 ∩ eToro catalog, deduped) through the unmodified `vi-score.py` gate (score≥60 AND px ≤ 0.77×IV). **19 pass.**

### Gate-passers (the shortlist)

| Sym | Sector | Score | Px | IV | P/IV | Spread est | eToro slug |
|---|---|---|---|---|---|---|---|
| FOX | Communication Services | 84 | 63.189998626708984 | 61633299400.52 | 0.0 | 0.75% | fox.rth |
| CMCSA | Communication Services | 82 | 26.3799991607666 | 66.22 | 0.4 | 0.75% | cmcsa |
| HPQ | Technology | 80 | 28.389999389648438 | 39.75 | 0.71 | 0.75% | hpq |
| LEN | Consumer Cyclical | 80 | 75.91000366210938 | 135.61 | 0.56 | 0.75% | len |
| FOXA | Communication Services | 80 | 70.47000122070312 | 61633299400.52 | 0.0 | 0.75% | foxa |
| LULU | Consumer Cyclical | 77 | 95.68000030517578 | 165.95 | 0.58 | 0.75% | lulu |
| FISV | Unknown | 76 | 48.65999984741211 | 83.95 | 0.58 | 0.75% | fisv |
| DVN | Energy | 75 | 40.90999984741211 | 65.71 | 0.62 | 0.75% | dvn |
| SMCI | Technology | 73 | 21.579999923706055 | 30.26 | 0.71 | 0.75% | smci |
| BKNG | Consumer Cyclical | 70 | 155.47000122070312 | 2272.33 | 0.07 | 0.75% | bkng |
| ERIE | Financial Services | 68 | 267.8800048828125 | 6712.08 | 0.04 | 0.75% | erie |
| T | Communication Services | 66 | 22.530000686645508 | 31.38 | 0.72 | 0.75% | t.rth |
| SNDK | Technology | 66 | 85.58999633789062 | 280.18 | 0.31 | 0.75% | sndk |
| OXY | Energy | 65 | 50.11000061035156 | 75.67 | 0.66 | 0.75% | oxy |
| APTV | Consumer Cyclical | 63 | 36.34000015258789 | 89.2 | 0.41 | 0.75% | aptv |
| SYF | Financial Services | 63 | 62.470001220703125 | 118.3 | 0.53 | 0.75% | syf |
| APA | Energy | 62 | 39.97999954223633 | 67.56 | 0.59 | 0.75% | apa |
| CHTR | Communication Services | 62 | 175.75999450683594 | 376.72 | 0.47 | 0.75% | chtr |
| TROW | Financial Services | 62 | 96.19999694824219 | 129.17 | 0.74 | 0.75% | trow |

**IV-sanity flag:** BKNG, ERIE, FOX, FOXA pass the gate but show P/IV < 0.25 — the unmodified scorer produced a near-zero P/IV (dual-class share-count/tag artifacts, same behavior as upstream vi-us-scores). Treat these as *score-pass, valuation-unverified* — do not size a position off the IV until the share-count path is checked.

### Top 20 by score (non-gated)

| Sym | Sector | Score | Gate | Px | IV | P/IV |
|---|---|---|---|---|---|---|
| QCOM | Technology | 80 | — | 155.64999389648438 | 130.08 | 1.2 |
| INTU | Technology | 80 | — | 277.489990234375 | 195.94 | 1.42 |
| UHS | Healthcare | 79 | — | 178.02000427246094 | 184.48 | 0.96 |
| LDOS | Technology | 79 | — | 141.5800018310547 | 106.26 | 1.33 |
| CTSH | Technology | 79 | — | 61.41999816894531 | 62.66 | 0.98 |
| CI | Healthcare | 78 | — | 258.95001220703125 | 258.08 | 1.0 |
| AOS | Industrials | 78 | — | 64.27999877929688 | 54.27 | 1.18 |
| NKE | Consumer Cyclical | 78 | — | 34.15999984741211 | 38.67 | 0.88 |
| ACN | Technology | 77 | — | 238.92999267578125 | 179.76 | 1.33 |
| EOG | Energy | 77 | — | 140.0 | 165.51 | 0.85 |
| LII | Industrials | 76 | — | 358.5799865722656 | 256.51 | 1.4 |
| TXT | Industrials | 76 | — | 81.05999755859375 | 64.54 | 1.26 |
| MELI | Consumer Cyclical | 76 | — | 1456.27001953125 | 459.78 | 3.17 |

## Crypto — bars + stats (no VI score yet)

Bars: Binance USDT daily via `fetch_crypto_bars.py` into the lab data dir (`data/*_usdt.csv`). Stats only — there is no crypto scoring pipeline; these are momentum/vol context for when a crypto VI variant exists.

| Base | Price | vs SMA50 | vs SMA200 | Ann vol (90d) | Bars |
|---|---|---|---|---|---|
| aave | 89.6 | below | below | 0.724 | 1826 |
| ada | 0.1235 | below | below | 0.603 | 1826 |
| algo | 0.0947 | above | below | 0.886 | 1826 |
| amp | 0.00046 | below | below | 1.364 | 1826 |
| apt | 0.3337 | below | below | 0.89 | 1518 |
| arb | 0.102 | below | below | 0.86 | 1363 |
| atom | 0.982 | below | below | 0.676 | 1826 |
| avax | 5.699 | below | below | 0.753 | 1826 |
| axs | 0.508 | below | below | 0.71 | 1826 |
| bal | 0.967 | below | below | 0.978 | 1219 |
| band | 0.1203 | below | below | 0.623 | 1826 |
| bat | 0.0586 | below | below | 1.229 | 1826 |
| bch | 186.1 | below | below | 0.803 | 1826 |
| btc | 46894.7 | below | below | 0.475 | 1826 |
| btg | 17.65 | below | below | 0.904 | 314 |
| cake | 1.4 | below | below | 0.575 | 1826 |
| chz | 0.00672 | below | below | 0.591 | 1826 |
| comp | 11.17 | below | below | 0.804 | 1826 |
| crv | 0.1252 | below | below | 0.723 | 1826 |
| dash | 28.22 | below | below | 0.772 | 1826 |
| doge | 0.04733 | below | below | 0.605 | 1826 |
| dot | 0.557 | below | below | 0.706 | 1826 |
| ena | 0.1031 | below | below | 1.078 | 987 |
| ens | 2.87 | below | below | 0.565 | 1826 |
| etc | 4.78 | below | below | 0.594 | 1826 |
| eth | 1453.88 | below | below | 0.48 | 1826 |
| fet | 0.0857 | below | below | 0.894 | 1826 |
| fil | 0.4026 | below | below | 0.808 | 1826 |
| gala | 0.001108 | below | below | 0.812 | 1826 |
| gno | 70.33 | below | below | 0.484 | 1826 |
| hbar | 0.04751 | below | below | 0.849 | 1826 |
| hype | 61.73 | below | — | — | 82 |
| icp | 1.469 | below | below | 0.763 | 1826 |
| imx | 0.0701 | below | below | 0.726 | 1800 |
| inj | 4.823 | below | below | 0.917 | 1826 |
| jup | 0.1994 | below | below | 0.876 | 1049 |
| ksm | 2.04 | below | below | 0.648 | 1826 |
| ldo | 0.1887 | below | below | 0.812 | 1681 |
| link | 7.18 | below | below | 0.589 | 1826 |
| lrc | 0.01879 | below | below | 0.636 | 1569 |
| ltc | 39.2 | below | below | 0.626 | 1826 |
| mana | 0.0494 | below | below | 0.62 | 1826 |
| morpho | 1.363 | below | below | 0.689 | 438 |
| near | 2.494 | below | below | 1.091 | 1826 |
| neo | 1.339 | below | below | 0.608 | 1826 |
| ont | 0.02982 | below | below | 0.565 | 1826 |
| op | 0.0626 | below | below | 0.954 | 1658 |
| pengu | 0.003216 | below | below | 0.78 | 728 |
| pol | 0.06112 | below | below | 0.565 | 823 |
| pyth | 0.04189 | below | below | 0.868 | 1047 |
| qnt | 116.04 | below | above | 1.989 | 1826 |
| render | 1.059 | below | below | 0.717 | 872 |
| sand | 0.02777 | below | below | 1.2 | 1826 |
| sei | 0.02985 | below | below | 0.827 | 1218 |
| sky | 0.04296 | below | below | 0.819 | 454 |
| snx | 0.114 | below | below | 0.678 | 1826 |
| sol | 57.25 | below | below | 0.554 | 1826 |
| storj | 0.0298 | below | below | 0.933 | 1724 |
| strk | 0.03936 | above | above | 2.431 | 1029 |
| stx | 0.1958 | below | below | 0.848 | 1826 |
| sui | 0.5753 | below | below | 0.767 | 1322 |
| tao | 150.9 | below | below | 0.762 | 978 |
| theta | 0.119 | below | below | 0.697 | 1826 |
| tia | 0.2431 | below | below | 1.067 | 1141 |
| trb | 12.05 | below | below | 0.691 | 1826 |
| trump | 0.828 | below | below | 0.845 | 695 |
| uni | 4.003 | below | below | 0.893 | 1826 |
| vet | 0.003967 | below | below | 0.667 | 1826 |
| w | 0.00704 | below | below | 1.071 | 986 |
| wif | 0.113 | below | below | 0.792 | 1015 |
| wlfi | 0.0069 | below | below | 1.181 | 470 |
| xlm | 0.1217 | below | below | 0.598 | 1826 |
| xrp | 0.7755 | below | below | 0.515 | 1826 |
| xtz | 0.1874 | below | below | 0.769 | 1826 |
| yfi | 1374.0 | below | below | 0.543 | 1826 |
| zec | 710.06 | below | below | 1.015 | 1826 |
| zen | 3.161 | below | below | 0.716 | 1826 |
| zrx | 0.0639 | below | below | 0.581 | 1826 |

## Commodities / indices / FX — lab bars

| Series | Price | Last date | Bars | vs SMA50 |
|---|---|---|---|---|
| usd_eur | 0.92920004 | 2026-12-11 | 3164 | above |
| usd_thb | 34.07 | 2026-12-11 | 3163 | above |
| xau_usd | 3743.699951 | 2026-12-11 | 5452 | below |
| xau_usd_av_backup | 3833.800049 | 2026-12-06 | 5405 | below |
| xau_usd_ohlc | 3743.699951 | 2026-12-11 | 4010 | below |

## Watchlist shortlist

If the eToro account returns: **19 US equities pass the VI gate** (table above). Crypto has bars but no score — treat the above/below-SMA200 names as the only ones with any signal, and remember eToro's ~1.5%+ crypto spread makes short-horizon crypto trades structurally unprofitable unless the edge is very large. Non-US listings are cataloged but uncovered — no fundamentals pipeline exists for them in v1.

Refresh: weekly job `etoro-universe-scan` (ssot.jobs.yml) rebuilds the catalog from the sitemap, refreshes crypto/lab bars, and re-scores the index-union set.
