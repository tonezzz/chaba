# Flow vs narrative — checking "institutions are buying/selling gold" claims against GLD tonnes

Card: `gold-flow-backtest` (OPS-2391) · Date: 2026-12-14
Ground truth: `experiments/gold-thb-usd-causality/data/gld_flows.csv` — SPDR GLD daily tonnes held since 2004-11. A "tonnes" change IS the creation/redemption flow; no estimation needed.

## The verification method

For any claim of the form "GLD/SPDR bought/sold X tonnes (or $Y) over window W":

1. Take `tonnes` at the last GLD row ≤ claim-start and ≤ claim-end (file is daily, ~1–3d publication lag).
2. `Δtonnes = end − start`. Sign = flow direction; magnitude checkable to ±0.01t.
3. Sanity bounds: |Δ| > ~50t/week is historically extraordinary (see extremes below); claims of "billions buying" map to ~tens of tonnes, not hundreds.

Claims about **global** gold ETFs, **China**, or **central banks** are NOT verifiable from GLD tonnes alone — see limits.

## Verified claims (Dec 2026 sample)

| claim (source, date) | claimed | actual Δtonnes | verdict |
|---|---|---|---|
| "GLD shed about 10 tonnes" in week to Nov 20 (beincrypto/Kobeissi, Nov 25) | ~−10 t | **−9.98 t** (Nov 13→20) | accurate |
| "GLD +6.55 tonnes w/w" into Dec 4 (muenzkauf, Dec 7) | +6.55 t | **+6.55 t** (Nov 27→Dec 4) | exact |
| "GLD added 4.84 t from Nov 28 to Dec 3" (tradingnews/XInvest, Dec 10–11) | +4.84 t | **+4.84 t** (Nov 27→Dec 3) | exact |
| "global gold ETFs −20 t last week" (Kobeissi, Nov 24) | −20 t global | GLD-only −9.98 t that week; global incl. other funds/plausible | direction ok, needs WGC for exact |
| WGC: November global ETF outflows −21 t, SPDR −$988M (gfmreview, Dec 9) | outflows | GLD Oct 30→Nov 27 = **−13.77 t** | consistent (GLD is the largest single fund; global −21 t plausible) |
| GoldSquawk "GLD 1,033.9 t, −7.2 t in a month" (as of Dec 11) | −7.2 t/mo | Nov ~11→Dec 10 ≈ **−7 t** | accurate |

**Takeaway:** recent ETF-flow headlines are quantitatively accurate when they cite GLD tonnes — the numbers trace exactly to the SPDR archive. The risk is not bad math; it's **scope creep**: a true "GLD −10 t" gets retold as "institutions dumping gold" when it is one US ETF's weekly flow.

## What the data says lately (context for the claims)

- GLD holdings: 1,065.1 t (Jan 2) → 1,034.4 t (Dec 10) = **−30.7 t YTD 2026** — the fund has bled ~3% of holdings this year despite gold near records. Late-2026 narrative of "outflows" is correct; the small December re-add (+6.55 t w/w to Dec 4) is also real but tiny vs the year.
- Monthly path: Sep +13.3 t, Oct −14.1 t, Nov −13.8 t, Dec-to-date +6.6 t — flows whipsaw with price; nothing like sustained "smart money accumulation" in the ETF data.

## Historical extremes (sanity anchors for claim-checking)

Largest 5-session creations: 2009-02 (+129 t — post-crisis ETF boom), 2008-09 (+111 t — bailout rally).
Largest 5-session redemptions: 2011-08 (−60 t — US downgrade crash), 2013-04 (−54.5 t — bear market), 2008-04 (−50.6 t).
Anything claimed outside ±~60 t/week deserves scrutiny; ±100+ t/week has happened only in 2008–09.

## Limits — what GLD tonnes canNOT verify

- **"China is buying"**: Chinese demand shows up in SGE withdrawals and PBoC/SAFE reserve reporting (monthly, ~2-month lag) plus WGC quarterly tonnage-by-country — none daily, none in GLD. A headline "China bought X tonnes" is checkable only against those lagged sources, never against GLD.
- **Central-bank buying**: same story — WGC quarterly, PBoC monthly ~2mo lag. Regime context only.
- **Other ETFs**: IAU, GLDM, Xetra-Gold, Asian funds are separate trusts. "Global ETF flows" claims need WGC's aggregate (published ~monthly, lagged); GLD is the biggest single fund (~1,034 t of ~4,254 t global per WGC Nov-2026) but not the whole.
- **Futures/spec positioning**: that's `cot_gc.csv` (weekly, +4d lag) — complementary, not interchangeable with ETF flows.
- **Premium/discount**: `gld_flows.csv` also carries `premium_discount` (% vs NAV) — a demand-pressure tell worth watching alongside tonnes, but noisy day-to-day.

## Bottom line

GLD tonnes is a reliable ground truth **for SPDR flow claims** — recent headlines citing it are accurate to the decimal. It is NOT evidence for broader "institutional/Chinese buying" narratives; those need SGE, WGC, and central-bank sources with weeks-to-quarters of lag. When a claim says "institutions are buying gold" and the only number offered is GLD tonnes, the honest translation is "the largest US gold ETF had X tonnes of net creations that week" — real, verifiable, and much narrower than the headline.
