# VI expansion plan — decision-grade assessment (2026-12-14)

**Scope:** assess the plan to expand the VI scored universe (TH mid-cap, TH full SET,
US, eToro catalog, other assets). **Advisory only.** No change to `vi-score.py`,
`vi-paper.py`, gates, ledgers or jobs. `data/vi-score/` and `data/vi-us-pilot/` are
**absent** in this checkout — no cache-derived number appears here; every figure is
read from a committed report or card.

**There is no single plan document.** The plan below is reconstructed from six cards
plus the SSOT job entries. It was never written down as one coherent sequence — which
is itself part of the finding.

---

## 1. What the plan is today

| # | Step | Scope | Status | Evidence file | Card |
|---|---|---|---|---|---|
| 1 | TH mid-cap | 80 → ~150 names (SET liquidity ranks 81-150) | **done** (refuted) | `vi-midcap-universe-2026-12-14.{md,json}` | `vi-mid-cap-universe-expansion-score-flag-080f5f` |
| 2 | TH full SET | ~800 listings, tiered weekly sweep (~929 S-type per verified list) | backlog, **never ran** | card spec only — no report exists | `set-all-universe-expand` |
| 3 | US design + pilot | 12 hand-picked US names, EDGAR fundamentals | **done** | `vi-us-extension-2026-12-14.md` | `vi-us-extension-design-pilot-scoring-for-761d8c` |
| 4 | US build | EDGAR adapter + 518-name universe + sector overrides | **done** | `vi-us-universe/-scores/-validation-2026-12-14.*` | `vi-us-build-edgar-adapter-universe-secto-3c0d75` |
| 5 | US shadow book | mark-only paper leg on 85-name overlap + degenerate flags | **done** | `vi-us-paper-2026-12-14.*`, `vi-us-degenerate-flags-2026-12-14.*` | `vi-us-shadow-book-start-accumulating-us-7dcd7a` |
| 6 | eToro catalog | 15,315 instruments enumerated + scanned | **done** | `etoro-scan-2026-12-14.json`, `data/etoro/catalog-summary.json` | `etoro-universe-instrument-catalog-evalua-7b8e56` |
| 7 | Other assets | crypto/commodities/indices via lab bars | **done** (stats only) | same eToro report §"Crypto" | same card |

Plan hygiene, before any analysis:

- Step 4 has a **duplicate still open in backlog**: `vi-us-extension-build-edgar-adapter-universe-sector-ov-9f3a1c`
  (ref OPS-2275) duplicates the done card 3c0d75 (OPS-2425). Two cards, one job.
- Step 2 burned **four attempt-cap cycles (8 dispatch attempts)** and failed every one on
  lane admission (`set-all-universe-expand.yml`, `last_failure: exit=1`, "profile admission
  refused", "staged opencode envelope unexecutable"), so it has produced exactly zero
  artifacts in two days of trying.
- No card, anywhere, states a *portfolio* question this expansion is meant to answer.

---

## 2. Evidence per step

### Step 1 — TH mid-cap 80 → 150: **evidence says no**

Verified in the JSON myself: `replay.core80.excess = 0.1973803` (+19.7pp),
`replay.all150.excess = -0.1032729` (−10.3pp). Same window, same scorer, same costs.

| Lens | core80 | mid70 (ranks 81-150) | Source |
|---|---|---|---|
| Quintile spread 3m / 6m / 12m | +1.8% / +6.1% / +8.9% | **−1.9% / −2.7% / −4.5%** | `vi-midcap-universe-2026-12-14.md` §3 |
| Pooled ρ (3/6/12m) | .134 / .150 / .178 | .048 / .022 / .075 | same |
| Gate pass rate | 8.8% (121/1378), mean 54.7 | **9.1% (106/1170), mean 58.5** | same |
| Replay excess | **+19.7pp** | **−17.6pp** | `vi-replay-midcap-{core80,mid70}.json` |
| Expanded (all150) | — | **−10.3pp**, maxDD −34.0% | `vi-replay-midcap-all150-2026-12-14.md` |

The tier scores *higher* (58.5 vs 54.7) and passes the gate *more often* (9.1% vs 8.8%)
while predicting *worse* returns (−4.5% 12m spread). That is not "coverage missing". It is
a scorer miscalibrated across size tiers — profitability 0.53 vs 0.43, balance-sheet 0.56
vs 0.44 component means (`vi-midcap-universe-2026-12-14.json`, `component_means`).
Selected mid names returned −0.09%/quarter vs +3.61% for selected core names, and mid
names took 106 of 227 selection slots (`selection_mix_all150`).

Caveat that cuts against the plan, not for it: the universe is today's liquid names, and
90 of 167 PIT-tail symbols have no Yahoo data at all (report §2). Delisted mid-cap losers
are outside the measurement, so −10.3pp is the *flattering* estimate.

### Step 2 — TH full SET (~800-929): **no evidence**

There is no report. There is no scored universe above rank ~150. Coverage on the Yahoo
path dies around turnover rank 227-288 (`vi-midcap-universe-2026-12-14.md` §2: 77/167
tail names have deep data, 90 have nothing). The card's own target is 929 common shares
(`set-all-universe-expand.yml` comms: S=929 of 4,070 instruments), i.e. it proposes to
harvest roughly 6× more names than the scorer has ever been tested on, in a lane
(`set50-factsheet-collect`, `/api/set` factsheets) that is **not the lane the score reads**
(`vi-score.py` reads Yahoo timeseries + siamchart turnover). More factsheet JSON does not
by itself move a single score.

Mark: **no evidence of payoff, no measurement plan, no executed run.**

### Step 3 — US design + pilot: **evidence of feasibility, not of edge**

- 0/12 gated (`vi-us-extension-2026-12-14.md` §2). The pilot's own conclusion: "expect the
  MOS gate to pass rarely... the US leg's value is diversification and data quality, not a
  higher hit rate."
- But the pilot *did* prove the score math ports: ROE, P/E, P/B, dividend yield within
  plausible distance on all 12 names; the divergences are the flagged ones (banks, REITs).

Feasibility yes. Edge: not tested by this step.

### Step 4 — US build: **feasibility confirmed; the headline replay number is from the wrong source**

Positive evidence that gets quoted:

| Metric | Value | Source |
|---|---|---|
| Rule-faithful US replay excess | **+23.4pp** (portfolio +132.5%, bench +109.1%, CAGR 22.1%) | `vi-us-replay-2026-12-13.md` |
| Quarters | 18, top-quintile fallback used in 8 of them | same |

**That replay is Yahoo-based** (`vi-backtest` PIT obs, "US_TICKERS is today's ~89-name
large-cap list", `vi-us-replay-2026-12-13.md` caveats). It does **not** validate the EDGAR
pipeline. The EDGAR path has exactly one cross-section (2026-12-14) and no history, so the
+23.4pp has never been reproduced on the data source that would actually run.

What the EDGAR build actually shows at its single date:

| Metric | Value | Source |
|---|---|---|
| Universe | 518 pass $25M median dollar volume (518/518 passed — filter did no work) | `vi-us-universe-2026-12-14.json` |
| Scored (master path) | 85 | `vi-us-scores-2026-12-14.md` |
| Raw gate passes | 3 (CMCSA, BKNG, T) | same |
| Degenerate-flagged | **16 of 85 = 18.8%** | `vi-us-degenerate-flags-2026-12-14.md` |
| Eligible after flags | **2** (CMCSA, T) vs MIN_GATE 5 | same |
| Rule that actually fired | **top-quintile fallback**, 14 of 69 | `vi-us-paper-2026-12-14.md` |
| Rank agreement vs run-2 | ρ = 0.55 (n=85) | `vi-us-validation-2026-12-14.md` |

Read plainly: on the honest data path the US leg **cannot currently run its own rule**. Two
eligible names, fallback engaged on day one.

### Step 5 — US shadow book: **operationally running, evidentially empty**

Book NAV $100,000, cum 0.0%, one row in `Recent periods`
(`vi-us-paper-2026-12-14.md`). Zero forward periods. It is a ledger, not evidence — which
is correct for a pilot, but nothing in it supports promoting anything.

### Step 6 — eToro catalog: **coverage, not edge**

| Metric | Value | Source |
|---|---|---|
| Instruments enumerated | 15,315 (stock 8,228 + stock_or_etf 6,703) | `data/etoro/catalog-summary.json` |
| Mapped to vi-us-edgar | 6,713 | same |
| Actually scored | **486** (7.2% of mapped) | `etoro-scan-2026-12-14.json` (`edgar.n_scored`) |
| Gate passers | 19, of which **4 have P/IV < 0.25** = valuation artifacts | `etoro-scan-2026-12-14.md` |
| Uncovered | **8,422** — no fundamentals source in v1 | `catalog-summary.json` |
| Spread drag (RT) | 0.75% stock, 1.5% crypto, 0.08% index | `etoro-scan-2026-12-14.json` (`spread_est_pct`) |

The 19-name shortlist already carries its own disproof: FOX and FOXA report
IV = 61,633,299,400 with P/IV 0.0, and BKNG/ERIE P/IV <0.25. At least 21% of the gate
passes are broken arithmetic, not cheap stocks. Meanwhile 8,422 instruments — the majority
of the catalog — have no fundamentals path at all, so "15,315 instruments" is a storefront
count, not a universe.

### Step 7 — crypto / commodities / indices: **no pipeline, no evidence**

166 crypto with bars and trend/vol stats, "NO VI score pipeline for crypto yet"; 14
lab-bar series (`etoro-scan-2026-12-14.md`). There is nothing to score and no proposal for
how to score it. Widest spread of any asset class (1.5% crypto).

---

## 3. The economics of breadth

Breadth only helps if all three hold. Test each.

### (a) Does the score's edge survive in the added tier?

| Step | Verdict | Number |
|---|---|---|
| TH mid-cap | **No** | mid70 12m spread −4.5%, replay −17.6pp vs core80 +8.9% / +19.7pp |
| TH SET-800 | **Untested** | no scored universe past ~150; 90/167 tail names have no data |
| US | **Unproven on the live source** | EDGAR = 1 cross-section; the +23.4pp is Yahoo-based |
| eToro uncovered 8,422 | **Unexaminable** | no fundamentals source exists |
| crypto/commodities/indices | **No score at all** | bars and vol stats only |

And a harder version of the same question, at *current* breadth: the eval says the edge is
not established even in the core.

| Strategy | Net excess CAGR | DSR | CI p5 |
|---|---|---|---|
| dividend-owner | +16.3% | 0.90 | +8.5% |
| vi-v1-no-quality | +13.3% | 0.89 | +7.1% |
| **vi-v1 (live paper scorer)** | **+6.7%** | **0.68** | **−0.0%** |
| random-control | +2.7% | 0.33 | −3.2% |
| quality-profitability | −2.7% | 0.20 | −11.6% |
| consistency-only | −12.0% | 0.11 | −19.0% |

(`vi-eval-2026-12-14.md`.) Not one strategy clears DSR ≥ 0.95 — the eval's own promotion
bar. The live scorer's 5th-percentile excess is −0.0%. Two legs the plan implicitly trusts
(quality-profitability, consistency) are **negative** (−2.7%, −12.0%), and removing the
quality leg *raises* net excess from +6.7% to +13.3%. The edge sits in two sectors:
dropping Financial Services alone cuts the Q5−Q1 spread from +8.9pp to +3.2pp
(`vi-sector-decay-2026-12-13.md`), and Consumer Cyclical/Utilities/Real Estate are inverted
(−0.169, −0.175, −0.153 ρ).

**Adding names widens a signal that is itself unvalidated and sector-concentrated.**

### (b) Net of spread and turnover

- The replay charges a **flat 0.4% RT** for every tier (`vi-paper.py` `COST_RT = 0.004`)
  and the eval 0.15%. **No TH bid-ask data exists in the repo.** The mid-cap tier's
  liquidity cost is therefore *unmodelled*, and the −10.3pp is measured at core-tier costs.
  Real mid-cap spread makes it worse, not better.
- Turnover rises with noise: `random-control` turns over 85% vs `vi-v1` 14%
  (`vi-eval-2026-12-14.md`). A tier with negative spread produces selection churn without
  return — costs accrue, excess does not.
- US rail arithmetic: eToro stock spread **0.75% RT** (`etoro-scan-2026-12-14.json`) vs
  **0.4%** assumed in the replay and **0.10%** commission at Webull Securities Thailand
  (`vi-us-expansion-research-2026-12-13.md`). Choosing eToro pays ~1.9× the model and ~7×
  the cheapest researched rail, on a strategy whose TH net excess is +6.7%/yr. **The broker
  choice is a bigger return lever than the universe choice**, and the plan treats eToro as
  a starting point rather than a cost decision.
- Position count: core80 selects 6.7 names/quarter; all150 selects 12.6
  (`vi-midcap-universe-2026-12-14.md` §3). Same capital over twice the names halves
  position size inside the *less* liquid tier — the exact place where size hurts.

### (c) Can forensics and human review reach the new names?

- **Forensics: yes, cheaply.** `vi-flags.py` runs the same timeseries endpoint; 6/6
  mid-cap smoke names fetched with all 7 flags computed (`vi-flags-midcap-smoke-2026-12-14.*`).
  Extending flags needs no new data. This is a real, free coverage win — for *checking*,
  not for *selecting*.
- **Human review: this is the wall.** The assess card's own diagnosis: "human deep-read is
  the bottleneck — only 3 names done (BANPU/M/RCL) vs 167 machine-scored"
  (`vi-assess-automated-5-block-assessment-d-105d45.yml`). State today: 46 assessment
  drafts on disk, **38 with an empty verdict**, 6 `watch`, and 2 verdicts in the tracker
  (`docs/reports/assessments/`, `vi-verdict-report-2026-12-14.md`). At the card's
  post-drafting rate of 15-20 min/name, 167 names is **42-56 human hours**; +70 mid-caps is
  **+18-23h**; the 486 eToro US names would be **+121-162h**.
- Worse, the mid-cap tier generates *more* candidates per machine pass (9.1% vs 8.8% gate
  rate) on a *worse* signal. Expansion loads the human queue precisely where machine
  precision is lowest. That is the wrong direction of traffic.

---

## 4. Risks, ranked

1. **Survivorship in the added tiers (highest).** Universe = today's liquid names
   (`vi-midcap-universe-2026-12-14.md` caveats; `vi-us-universe.py` docstring: "biased
   toward survivors — delisted/acquired names are absent"). 90 of 167 PIT-tail symbols have
   no data at all — the dead are structurally missing from mid-cap measurement, and US PIT
   membership is a current-membership snapshot. Every expansion number is an upper bound.
2. **Thin-liquidity spread (unmodelled).** Replay charges 0.4% RT flat, no tier term, no TH
   bid-ask series anywhere. Mid-cap and SET-tail costs are assumed, not measured. The
   first real fill would discover the gap.
3. **PIT / restatement.** EDGAR `companyfacts` "keeps latest-restated values per
   (start,end)"; true as-filed PIT needs SEC Financial Statement Data Sets
   (`vi-us-edgar.py` docstring). Yahoo restatements leak into "PIT" TH fundamentals
   (`vi-eval-2026-12-14.md` caveats). Broadening multiplies the surface where this bias
   operates.
4. **Coverage illusions — "no flags" meaning "not checked".** 8,422 eToro instruments with
   no fundamentals source; 18.8% of scored US names degenerate (16/85); 4 of 19 eToro gate
   passers with broken IV; FISV scoring "Unknown" sector; a `--thai 80` scope producing
   TOA.BK/SYNTEC.BK "flags-not-computed" (card `vi-mid-cap-...080f5f`). Breadth grows the
   set of names that *look* covered while being unchecked.
5. **Data-source fragility (Yahoo vs EDGAR).** Yahoo: crumb auth, 429s, gutted BS/CF
   modules, ~5-point timeseries caps. EDGAR: stable HTTPS, deeper history, but CIK
   misresolution (XOM → CIK 2115436, a Form-4-only holdco), tag migration, stale dei share
   counts (V needed a manual override). Two fragile sources across three markets, with no
   reconciliation between them — US scores from EDGAR are not comparable to TH scores from
   Yahoo (`vi-us-replay-2026-12-13.md` caveats: no US owner fields → owner term partially
   neutral).
6. **Operational cost of sweeps (lowest, but real).** `set50-factsheet-collect`: 52 tickers
   × 17 endpoints ≈ 15 min daily (`ssot.jobs.yml` line 6406). Tier-2 SET proposal: ~4,500
   fetches, 1.5-2.5h weekly, 3h timeout, ~280MB/snapshot (card spec). Measured VI refresh:
   ~2.5 min for 80 names warm on idc03, 45m timeout cold (`ssot.jobs.yml` `vi-paper-refresh`).
   A 929-name sweep is ~25 min of scoring — cheap. But it is cheap *infrastructure for a
   signal that does not exist yet*, and the card has already burned four dispatch attempts
   on lane admission while producing nothing.

---

## 5. Recommended sequence with gates

Do these in order. Each gate is measurable and already computable from committed artifacts.

**Step A — freeze the TH expansion. (now, zero cost)**
Close step 1 as refuted; it is already `done` with a negative result — record the decision so
it is not re-proposed. Do **not** re-open mid-caps.

- Gate to ever revisit: score calibration fixed across size tiers, **and** `all150` replay
  excess ≥ `core80` excess on the same 18-quarter window.
- Today the gap is **30.0pp** (−10.3 vs +19.7). Nothing else about mid-caps matters until
  that gap closes.

**Step B — extend the flag layer, not the selection layer. (now, ~free)**
`vi-flags.py --thai 150` (report §4 recommendation). Closes the TOA.BK-class
"no flags = not checked" gap without touching the book. Cost ≈ minutes, no new data.
This is the only broadening the evidence actually endorses today.

**Step C — the only decisive test: US on EDGAR history. (~1-2 dispatch units)**
The +23.4pp is Yahoo-based and one window; EDGAR has one cross-section. Until the replay is
re-run on EDGAR with degenerate filtering, the US leg has *no* validating evidence.

- Build: harvest SEC Financial Statement Data Sets (as-filed quarterly zips) for the 518-name
  universe, ≥16 quarters; score at each quarter-end with sector overrides + degenerate flags;
  replay the live rule.
- Gate to promote US out of pilot (all four must hold):
  1. ≥5 gate-eligible non-degenerate names in **2 consecutive** quarterly refreshes
     (today: 2 → fallback fired);
  2. degenerate rate **<10%** (today 18.8%);
  3. net excess vs equal-weight US benchmark **≥ +5pp** after 0.4% RT (today: unmeasured on EDGAR);
  4. a rail with **RT ≤ 0.30%** (Webull 0.10% / KTX-class), not eToro's 0.75%.
- If it fails, park the US leg entirely. It then joins mid-caps as tested-and-refuted.

**Step D — the actual bottleneck: the score itself. (parallel, gated by existing card rules)**
`vi-v1-no-quality` +13.3% and `dividend-owner` +16.3% vs `vi-v1` +6.7% means the composite
is spending risk on legs that subtract. Scorer-canonical is still open (v1 vs v2,
ρ=0.897 on identical US data, 3 vs 5 gate passes vs run-2). The card rule already says
adoption waits ≥2 quarterly refreshes — honour it, but put calibration *ahead* of any
further universe work.

**Step E — broker/rail decision only when capital is imminent.**
Webull 0.10% / KTX / IBKR per `vi-us-expansion-research-2026-12-13.md`. eToro is the worst
researched rail by spread and should not drive universe design.

**Explicitly do NOT, yet:**
- Do not build the SET-800 sweep (no scorer reaches it; 90/167 tail names have no data).
- Do not score crypto, commodities or indices (no pipeline, 1.5% spread).
- Do not promote the US leg on the 2026-12-13 replay (wrong data source).
- Do not treat the eToro catalog as a watchlist generator (7.2% scored, 21% of passes are
  arithmetic artifacts).
- Do not add names to selection without closing the review queue.

---

## 6. Cost / effort

| Step | Data cost | Runtime | Human hours | Main blocker |
|---|---|---|---|---|
| TH mid-cap 80→150 (done) | ~$0 (free Yahoo; ~10 min fetch for 70 names) | ~+2 min scoring (2.5 min/80 names warm) | 0 (decision only) | **signal is negative** — −10.3pp |
| TH SET-800 / 929 (proposed) | $0 licence, but needs a factsheet source the score does not read | ~4,500 fetches, **1.5-2.5h/wk**, 3h timeout, ~280MB/snapshot | absent — no plan exists for reviewing them | **no evidence of payoff**; scorer coverage ends ~rank 227-288 |
| US build (done) | $0 (EDGAR + Yahoo) | ~10 min per ~600-name refresh (design est.) | ~3-4 dispatch units spent | sector semantics (banks/REITs/utilities) |
| US EDGAR PIT replay (proposed, Step C) | $0 (SEC bulk zips) | one-off harvest + 16-quarter replay, est. <1h compute | ~2-4h review of results | **as-filed history must be harvested**; companyfacts keeps latest-restated |
| US shadow book (running) | $0 | seconds | ~0 | zero forward periods so far |
| eToro catalog (done) | $0 (one sitemap) | one fetch | ~0 | 8,422 uncovered; 0.75% RT spread |
| Crypto/commodities/indices | $0 (Binance/lab bars) | minutes | 0 | **no scoring pipeline exists** |
| Human review (the real cost) | — | — | **42-56h for 167 names** at 15-20 min each; +18-23h for +70 mid-caps; +121-162h for 486 US | 38 of 46 drafts have empty verdicts |

---

## 7. Verdict

**The expansion plan is mis-sequenced, and half of it is a distraction from the real
bottleneck.** The one step that was actually tested (TH mid-caps) came back negative —
+19.7pp → −10.3pp — and the plan's largest step (SET-800) has no evidence, no reachable
data path, and no executed run. The eToro leg is a *broker/spread* decision wearing a
*universe* costume, and its 15,315-instrument headline resolves to 486 scored, 19 gated,
4 of them arithmetic artifacts. Only the US leg has a real case, and its headline +23.4pp
is from Yahoo, not from the EDGAR pipeline that would actually run — which today produces
2 gate-eligible names out of 85 and falls back to top-quintile on day one. Breadth is not
the constraint anywhere in this evidence; the score's unproven edge (vi-v1 DSR 0.68,
CI p5 −0.0%), its sector concentration (dropping Financial Services: +8.9pp → +3.2pp), and
38 empty verdicts in the human queue are.

**Single next action:** run the US EDGAR as-filed replay (SEC Financial Statement Data Sets,
518-name universe, ≥16 quarters, degenerate flags applied) and gate promotion on ≥5
non-degenerate gate-eligible names in 2 consecutive quarters, degenerate rate <10%, ≥+5pp
net excess vs equal-weight US, and a rail at ≤0.30% RT. Everything else in the plan freezes
until that number exists.
