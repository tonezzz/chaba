# SET short-leg feasibility — decision memo — 2026-12-18

Card: `set-short-leg-feasibility`. Unblocks two parked registry
candidates whose only open question is whether the SHORT leg can
actually execute in Thailand:

- `sector-mom12-ls` (candidate) — short = bottom-tercile fine-sector
  names under the regime6m gate.
- `set-daily-gainer-ls` (wave-2, already `reject` in registry) —
  short = dead-cat gainers, the least-borrowable cohort.

This memo is research only — no live trading, read-only data + public
sources. New analysis this session: `research/set_ls_short_coverage.py`
→ `set-ls-short-coverage-2026-12-18.json` +
`set-ls-short-coverage-monthly.csv` (same dir).

## Verdict (up front)

**Q1 eligibility is a non-issue; borrow *inventory* is the constraint,
and it is survivable for sector-mom12-ls.** Post-2026-11-16 SET rules
make every SET100 constituent short-sale eligible — our entire eval
universe qualifies (100% of short-leg notional, verified PIT). The
binding constraint is broker borrow lists: the Bualuang SBL snapshot
covers ~70% of the sector-LS short notional in regime-up months, and
the TFEX Single-Stock-Futures list (~73% name coverage) plus a thin
offshore CFD tape (~37%) partially fill the gap. With same-sector
substitution the basket is tradeable — matching the OPS-2618 verdict.

**sector-mom12-ls → recommended: domestic stock-borrow (SBL) basket
with SSF/ETF fill-ins** (not a pure CFD basket — see §2). ETF-pair-only
expression is too coarse; long-only variant forgoes the
risk-adjusted gain the LS structure was adopted for.

**set-daily-gainer-ls → drop** (confirms the 2026-12-18 registry
reject): dead-cat cohort borrow coverage ~47% < 50% bar, and the
borrowable subset does not carry the edge. No alternative expression
fixes a selection effect — the names that revert are the names you
cannot borrow.

## Q1 — Short-sale list coverage

### Rule level (SET, verified)

Since **2026-11-16** the short-sale-eligible list = **SET100
constituents + Single-Stock-Futures underlyings + ETF + DR + NVDR**
(set.or.th trading-procedure/short-selling; SET News 84/2026;
consultation result tightening effective that date). Semi-annual
publication (Jan–Jun / Jul–Dec) + mid-cycle adjustments.

Our universe = SET50 ∪ SET100 PIT members; SET50 ⊂ SET100 in the PIT
data (verified: 0 SET50 symbols absent from SET100). So **every name
the strategies could short is eligible by rule at entry** — measured
100.0% SET100-PIT coverage of short-leg notional across all 239
rebalance months, both candidates' universes.

### Broker borrow level (the real gate)

New run of `set_ls_short_coverage.py` maps the actual short book —
for each monthly rebalance, bottom-tercile fine sectors (mom12,
identical signal to `set_sector_ls.py`), members EW within each
sector, group weight −1/n_bot — onto borrow lists:

| measure | all months (n=239) | regime-up only (n=137, 2007-06→2026-10) |
|---|---|---|
| SET100-PIT coverage (notional) | 100% | 100% |
| Bualuang SBL snapshot 2026-12-04 (notional) | 72.3% mean / 80.1% median | **69.8% mean / 72.5% median / p10 39.0%** |
| same, name-share (equal weight) | — | 72.5% mean / 73.3% median |
| TFEX SSF 124-underlying list (name-share) | — | 72.7% mean / 75.0% median |
| SBL ∪ SSF ∪ CFD47 (name-share) | — | 77.6% mean / 82.8% median |
| months with <50% SBL coverage | — | 21.9% |
| months with <30% SBL coverage | — | 3.6% |
| months with zero SBL names | — | 0% |
| avg short basket | 26.9 names | 27.1 names |
| unique names across regime-up months | — | 206 |

Basket shape: ~27 names/month across ~5 bottom-tercile sectors;
35 names recur in ≥25% of months (AOT, BTS, CK, STEC, SCC, TASCO,
ADVANC, TRUE, MAJOR, BEC…). Worst SBL-coverage months cluster in
2009–2010 (post-crisis) — and the snapshot is *today's* list applied
retroactively, so historical coverage was likely worse; treat ~70% as
an optimistic upper bound, consistent with the OPS-2638 convention.

Interpretation: eligibility ≠ inventory. Roughly 3 in 10 short-baht
has no borrow quote on one broker's list on a given day — but the
book is diversified across ~27 names in ~5 sectors, so same-sector
next-best-name substitution (already recommended in OPS-2618 §1.3)
plus SSF/ETF fill-ins covers the residual. This is an operations
problem, not a strategy-killer — unlike the daily-gainer cohort,
where coverage is ~47% *and* concentrated in exactly the names that
carry the edge.

### set-daily-gainer-ls cohort (already measured, OPS-2638)

Dead-cat events (mom6≤0, ≥+3% day): 46.8% SET100-PIT / 46.0%
Bualuang-SBL coverage; ≥+5%: 38.6%/38.8%; SET100∩SBL overlap 27.5–
34.9%. Below the pre-registered 50% bar → registry `reject`
2026-12-18. This memo adds nothing that reopens it (§5).

## Q2 — CFD route: thin, offshore, grey-zone

- Offshore CFD brokers DO list individual SET stocks, but coverage
  is a ~47-name large-cap tape. Concrete evidence: Just2Trade /
  Lime Trading "MT5 Global" XBKK stock CFD list = **47 tickers**
  (AAV, ADVANC, AMATA, AOT, BANPU, BBL, BEC, BJC, BLAND, BTS, CK,
  CPALL, CPF, CPN, DRT, DTAC, EGCO, GBX, HMPRO, IRPC, ITD, IVL, JAS,
  KBANK, KTB, LH, LPN, M, MEGA, MINT, PTTEP, PTTGC, PTT, QH, SAMART,
  SCB, SCC, SIRI, SMPC, STEC, TCAP, THAI, THCOM, TMB, TOP, TRUE, VGI),
  max leverage 1:2, swap-based financing (j2t.com instrument table,
  fetched 2026-12-18).
- Name-share of our regime-up short basket covered by that tape:
  **~37% mean** (median 37%, p10 25%) — the worst-covered route of
  the three.
- eToro does **not** accept Thai residents (SEC Investor Alert
  2021-07-21; brokersthai.com verification Aug/Sep 2026) — Tony's
  "eToro reactivating" note does not apply to SET names.
- Thai SEC does not license/regulate CFDs; access is via offshore
  entities in a grey zone (daytrading.com/th/cfd). Counterparty risk
  is real, financing/spread costs on XBKK CFDs are unpublished —
  cannot verify they beat SBL's ~3.5%/yr.
- Verdict: CFD single-stock route exists but covers ~1/3 of the
  basket, adds unregulated counterparty risk, and its all-in cost is
  unverifiable from public sources. **Not the primary route.** A CFD
  basket would only make sense as a satellite fill-in for names no
  Thai borrow desk will lend — and even then SSF covers more names
  domestically.

## Q3 — ETF-pair route: works, but captures maybe a third of the spread

Current SET sector ETFs (verified live 2026-12-15, OPS-2618 §2;
setinvestnow.com ETF types): **ENGY** (Energy & Utilities),
**BNK** (Banking), **PROPERTY**, **HC** (Healthcare), **COM**
(Commerce), **TECH**, **GREENETH** (Green Energy) — ~7 sector ETFs
vs 27 fine sectors in the eval.

- Right-now bottom-tercile sectors (FIN, FASHION, MEDIA, AUTO,
  HELTH…): only FIN partially maps (BNK ≠ all financials);
  FASHION/MEDIA/TOURISM have no ETF at all.
- Top-tercile (CONS, ICT, ETRON, PKG, STEEL, TOURISM, PETRO): only
  ICT → TECHETF maps directly.
- The alpha lives in fine-sector dispersion (CONS +149% vs FASHION
  −3% trailing-12m); ETF pairs collapse it to ~7 coarse buckets —
  OPS-2618 estimated ~a third of the spread survives.
- ETFs ARE short-eligible (post-Nov-2026 rules explicitly include
  them), so they are a legitimate *substitute leg* for unborrowable
  names inside the basket — not a standalone expression of the
  strategy.

## Q4 — Borrow cost reality vs the edges

- **SBL fee: ~3.5% p.a.** on borrow value, daily-accrued on close
  (Bualuang SBL Service Guide, verified; Phillip "3.5%+"; Kasikorn /
  Krungsri principal-model variants). Withholding tax 15% applies to
  the lender side. Collateral ~50% IM (borrower posts cash; some
  desks pay interest on collateral).
- Carry math: 3.5%/yr on 1× short notional ≈ **29bp/month**.
  The LS eval charged the short leg **45bp/month** (asym_15_45) —
  i.e. the model already assumes borrow + spread + slippage above
  the raw fee, and the gated result survives it (Sharpe 0.65 vs
  0.75 sym). Borrow reality is *inside* the modeled envelope, not
  above it — OPS-2618 called 0.45%/month "fair-to-slightly-
  conservative"; this memo agrees.
- Against the ~13–30bp per-event/round-trip edges cited for the
  single-name strategies: borrow carry is per-month on notional, so
  it is only fatal for edges smaller than ~30bp/month — which is
  exactly the daily-gainer situation after masking (net Sharpe
  −0.10…+0.33). For the sector LS the up-regime gross spread is
  ~1.4%/month, so 29bp carry is ~20% of gross — painful but not
  fatal, and already priced.
- **SSF alternative cost**: TFEX Single Stock Futures — 124
  underlyings (kasikornsecurities.com product page, list verified
  2026-12-18), contract = 1,000 shares, margin ~5–20% of notional,
  quarterly expiry (roll cost = basis, typically small for large
  caps), no borrow recall risk, centrally cleared. Effective
  financing ≈ implied repo rate embedded in futures basis — for
  Thai large caps this is generally **cheaper than 3.5% SBL** and
  availability is rule-based (any SSF underlying is short-eligible).
  Caveat: contract granularity (1000 shares) and basis risk on
  quarterly rolls; not every basket name has an SSF.
- **Regulatory drift**: SEC's 2027-01-01 SBL/short-sale tightening
  (stricter locate/KYC, dual domestic+overseas pool checks) may raise
  fees/reduce availability — re-check the 45bp/month assumption
  annually (OPS-2618 §1.5).

## Routes compared for sector-mom12-ls

| route | basket coverage | cost | risk | verdict |
|---|---|---|---|---|
| SBL stock borrow (TTB Wealth licensed) | ~70% of notional today; +substitution | ~3.5%/yr + spread | recall risk, 2027 tightening | **primary** |
| TFEX SSF short | ~73% name-share; rule-based availability | margin 5–20%, roll/basis | basis, contract size | **fill-in for uncovered names** |
| Sector ETF pair | ~7 buckets vs 27 sectors | ETF spread ~cheap | coarse — ~⅓ of spread | substitution only |
| Offshore stock CFD | ~37% name-share (47-name tape) | unpublished financing + counterparty | unregulated grey zone | not recommended |

## Recommendations

**sector-mom12-ls → trade via domestic stock-borrow basket**
(TTB Wealth SBL agreement — already licensed per OPS-2618 §1.4),
with two model upgrades before paper-ledger wiring:

1. **cover-on-SET100-demotion** rule (PIT membership data exists);
   a name dropping out mid-hold must be covered or substituted.
2. **borrow-refusal substitution** within the same bottom-tercile
   sector (next-best eligible name), SSF where an underlying exists,
   sector ETF as last resort. Expected residual uncovered notional
   ~20–30% — the eval's group-level spread is robust to
   within-sector substitution because the signal is sector-level.

This is *not* the card's literal "CFD basket" option — the evidence
says CFD coverage is the weakest of the three domestic-adjacent
routes. If Tony wants the decision framed in the card's four labels,
the closest honest mapping is: **neither ETF-pair-only nor
long-only-only; the borrow basket is the expression, with CFD
rejected**. Registry status can move candidate → paper-ledger
pending the two model upgrades above.

**set-daily-gainer-ls → drop** (confirms existing `reject`).
Borrow coverage ~47% fails the pre-registered bar, the borrowable
subset lacks the edge (masked Sharpe −0.10…+0.33), and no execution
route fixes a selection effect: the reverting names are the
unborrowable ones. Do not revive without a structurally different
expression (registry execution_notes already say this).

## Sources

- SET short-sale rules + eligible list (post-2026-11-16):
  set.or.th/en/market/information/trading-procedure/short-selling;
  SET News 84/2026 (2026-10-09); consultation result PDF
  media.set.or.th/set/Documents/2026/Jun/No21-HearingResult-*.pdf
- SBL terms/fees: bualuang.co.th/en/article/sblserviceguide (3.5% p.a.,
  ~50% collateral); phillip.co.th/en/sbl; kasikornsecurities.com SBL;
  krungsrisecurities.com SBL (via OPS-2618)
- TTB Wealth SBL license: SEC licensee register via
  thailicensecheck.com (OPS-2618 §1.4)
- TFEX SSF: kasikornsecurities.com/en/product/tfex/products/
  single-stock-future/single-stock-futures (124 underlyings, 1000
  shares/contract, margin 5–20%)
- CFD tape: j2t.com/solutions/mt5global/instruments/mt5/stock/
  thailand/ (47 XBKK stock CFDs, 1:2 leverage — fetched 2026-12-18);
  daytrading.com/th/cfd (grey-zone status); brokersthai.com eToro
  Thailand exclusion + SEC Investor Alert 2021-07-21
- Sector ETFs: setinvestnow.com/th/etf/types-of-etfs;
  OPS-2618 verified roster (ENGY/BNK/PROPERTY/HC/COM/TECH/GREENETH)
- Internal: docs/reports/set-ls-expression-feasibility-2026-12-15.md,
  set-sector-ls-2026-12-15.md, set-daily-gainer-v2-2026-12-18.md,
  set-ls-short-coverage-2026-12-18.json/.csv (this session)

## Reproduce

```
cd experiments/gold-thb-usd-causality
# needs gitignored data/: set.csv, set_pit_sectors.csv,
# set_constituents_pit.csv, set_pit_stocks/ (rsync from tony-dell
# exec checkout ~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/data/)
python3 research/set_ls_short_coverage.py --from 2007-01-01 \
    --out ../../docs/reports
```
