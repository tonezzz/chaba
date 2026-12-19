# FX intervention episodes + central-bank gold-buying regime — 2026-12-19

**Card:** `lab-fx-intervention-gold-politics` (ref OPS-2721),
Tony-approved chat 2026-12-19. Two untested event classes from the
coverage matrix, both tied to the live 51BG gold book.
**Method:** prereg → era-split → placebo, per
`docs/kb/event-research-framework.md`. Preregs:
`research/prereg/fx_intervention.yml`, `research/prereg/gold_politics.yml`.
**Deliverable: ANALYSIS + ADVISORY. No trades, no position changes.**

## Verdicts (headline)

| Leg | Class verdict | One-line read |
|---|---|---|
| A — FX intervention | **MONITOR** (thin) | BOT publishes no intervention dates; detection-proxy episodes show generic extreme-move mean reversion (USDTHB −0.66%/21td, p=0.047) but the 6 press-confirmed episodes show no reliable drift at n=5 — no tradeable intervention signal. SET index NULL. |
| B — Gold politics | **NULL** | High-CB-demand quarters coincide with *lower* XAU vol and slightly *lower* mean returns — CB buying is a defensive/contrarian regime marker, not a bullish conditioner. Inverted vs hypothesis; permutation p=0.125 (all), era-unstable. |

---

## LEG A — BOT FX intervention

### A.1 Data availability (the honest negative first)

BOT does **not** publish intervention dates or amounts:

- `bot.or.th` "Net Foreign Exchange Operations" page carries exactly
  **one** figure — `2026 H1: −383 million USD` — no history.
- `apigw.bot.or.th` dead (connection fails; OPS-2670 probe).
- IMF WPFXI dataset (official + estimated FXI, 120 countries) is
  key-gated: `data.imf.org` API → 403 Akamai, `api.imf.org` SDMX →
  204/key required.
- `app.bot.or.th` BTWS_STAT is alive (rid223 verified) but carries
  rates/CPI-class tables, no intervention series found.
- BOT officials confirm interventions only qualitatively in press
  briefings ("we have entered the market", "as evidenced by the
  increase in foreign reserves") — never dates or sizes.

### A.2 Harvest: detection + stated-confirmation hybrid

`experiments/gold-thb-usd-causality/research/fx_intervention_harvest.py`
(committed) → `experiments/event-store/events/fx_intervention.jsonl`
(**40 episodes**, 2015-02-26 → 2026-05-04):

- **price_signature (n=34, confidence=low):** USDTHB daily log-return
  residual vs a DXY-implied move (OLS β=0.449 on 3,046 days,
  2014-11→2026-12) with |resid| ≥ 1.0% (~top 1%), clustered within
  10 calendar days, anchored at max-|resid| day. These are
  "unexplained large baht moves" — the operational proxy for
  intervention; Thai idiosyncratic news days are the known
  contamination.
- **stated_confirmed (n=5) + stated_window (n=1, confidence=medium/low):**
  six press-verified BOT intervention windows — 2018-07 (sold USD,
  baht slide), 2020-11 (curb appreciation), 2022-10 (16-yr lows),
  2024-04 (breach of 37), 2024-08/09 (31-mo high), 2025-09 (4-yr
  strong baht). Anchored on the strongest |resid| day inside each
  stated window; `meta.date_note` discloses window-level dating.

Full episode table:
`experiments/gold-thb-usd-causality/data/fx_intervention_episodes.csv`
(gitignored). Coverage caveat: `usd_thb.csv` starts 2014-11;
`usd_thb_extended.csv` (1991+, close-only BOT reference series)
exists but is not scored by the pipeline asset.

### A.3 Pipeline results (`research/event_pipeline.py --class fx_intervention`)

USDTHB series asset + SET index series (extra_assets), windows
m1p1/m1p5/m1p21 = spec's 1d/5d/21d, anchor-shift placebo B=400,
exclusion ±10td, n_cand=400:

| asset | window | n | mean | p_placebo | era e1/e2 | verdict |
|---|---|---|---|---|---|---|
| USDTHB | m1p1 | 40 | −0.31% | 0.0025 | −0.13% / −0.48% | MONITOR (sub-cost) |
| USDTHB | m1p5 | 40 | −0.25% | 0.117 | −0.24% / −0.26% | MONITOR |
| USDTHB | **m1p21** | 40 | **−0.66%** | **0.047** | −0.50% / −0.83% | **PROMOTE** |
| SET | m1p1/m1p5/m1p21 | 40 | +0.06/−0.28/+0.81% | 0.83/0.43/0.34 | unstable | NULL |

Class verdict (best cell): **PROMOTE** mechanically — **but see the
honest read below; taxonomy records MONITOR.**

### A.4 Honest read — detection artifact, not intervention alpha

- The PROMOTE cell is carried entirely by `price_signature` rows
  (n=34, m1p21 mean −0.76%). Selecting days by |residual| ≥ 1%
  mechanically selects extreme moves, which mean-revert — this is a
  **selection-effect**, present for any extreme-move day, not
  evidence that BOT intervention predicts drift.
- The `stated_confirmed` subset — the rows closest to true
  interventions — shows **+0.20%** mean at m1p21 (n=5) and mixed
  signs elsewhere: underpowered, no reliable effect.
- Direction split is consistent with pure reversion: episodes where
  THB weakened (resid>0, n=17) drift −0.66%→ i.e. baht re-strengthens;
  episodes where THB strengthened (n=23) drift the other way.
- SET index: NULL on all windows — no risk-sentiment signature on
  intervention days (n=40 is adequate for a NULL read here).

**Verdict: MONITOR.** No public intervention dates exist to harvest;
the proxy signal is a volatility artifact; the stated subset is too
thin to confirm or kill. Revisit only if BOT ever publishes an
intervention series (its net-FX-operations page is the natural place).

---

## LEG B — Central-bank gold-buying regime

### B.1 Data: the open API the xlsx gate hid

OPS-2670 found gold.org xlsx downloads auth-gated and IMF APIs
key-gated. This run found the **goldhub central-bank dashboard's
backing JSON API is open and unauthenticated**:

```
GET https://fsapi.gold.org/api/cbd/v11/charts/getPage
    ?page=date_range&periodicity=QTD_FULL&startDate=2000-12-31&endDate=2025-12-31
```

→ quarterly official gold reserves (**tonnes**) for **123 countries**,
2000Q4→2025Q4 (API maxDate 2026-09-30). Raw JSON archived:
`experiments/gold-thb-usd-causality/data/wgc/cbd_qtd_full_2026-12-19.json`.

**Construction:** CB net demand (t/quarter) = Σ countries QoQ diff of
`gold_reserves_tns` (ffill for late reporters, ≥50 reporters/quarter).
**Honest caveat:** this is the *reported reserves-diff* proxy. WGC's
published "central bank demand" adds an estimate for **unreported
buying** — footnote on every GDT page. Cross-check vs published:

| year | WGC published CB demand | reserves-diff proxy |
|---|---|---|
| 2021 | ~450t | 407t |
| 2022 | 1,135.7t (record) | 411t |
| 2023 | 1,037.4t | 420t |
| 2024 | 1,044.6t | 313t |

The proxy captures reported changes only and **systematically misses
the 2022+ unreported surge** (~60-70% of recent demand per GDT Q3-2025
footnote). Regime labels for 2022+ are therefore conservative/noisy —
the true regime contrast is likely *stronger* than measured. Verified
published anchors scraped from GDT pages (2024Q1–2025Q3 + FY totals)
are archived under `data/wgc/gdt_pages/`.

### B.2 Regime study (`experiments/gold-thb-usd-causality/research/gold_cb_regime.py`)

Per quarter (n=100, 2000Q4–2025Q4): XAUUSD log-return sum, daily vol
(ann.), up-day share — vs CB net demand terciles and sign split.
Placebo = label-permutation test, B=10,000. XAU = `xau_usd_spliced.csv`
(1991+, splice 2000-08); XAU-THB leg = xau_usd × usd_thb_extended.

**XAUUSD, all quarters:**

| regime | n_q | mean qtr ret | ann. vol | up-share |
|---|---|---|---|---|
| CB demand tercile LOW | 34 | **+3.67%** | 18.2% | 53% |
| mid | 33 | +3.57% | 16.8% | 54% |
| HIGH | 33 | **+1.04%** | **14.8%** | 52% |
| sign: net buying | 67 | +2.38% | 15.7% | 53% |
| sign: selling/flat | 33 | +3.57% | 18.4% | 53% |

**Permutation p-values:** tercile mean-gap p=0.125 (all),
sign-gap p=0.423. Era split: pre-2022 tercile p=0.033 but **2022+
degenerates** (n=16, terciles 1/6/9) and is opposite-signed to a
bullish read — the significant pre-2022 gap is driven by net-*selling*
quarters coinciding with the 2009-2011 gold rally, i.e. CBs sold into
strength. **Era-unstable → fails the prereg PROMOTE/MONITOR bar.**

**XAU-THB leg:** same shape (low tercile +3.01% vs high +1.37%,
vol 19.7% vs 16.1%) — the THB leg inherits the USD result plus a
small USDTHB offset; no independent signal.

**Descriptive (untested) pattern worth noting:** high-CB-demand
quarters carry ~3.4pp *lower* annualized vol than low-demand
quarters — consistent with CB demand being a defensive bid that
clusters in stressed/weak-gold regimes. Useful context, not a
tradeable conditioner (labels are only knowable ~1-2 months after
quarter end anyway).

**Verdict: NULL** — adequately powered (n=100 quarters), no reliable
regime conditioning; if anything the sign is inverted vs the
"CB buying = bullish regime" hypothesis.

---

## Book relevance — 51BG position (advisory text only, no position changes)

Position context (`docs/reports/gold-book-recovery-2026-12-19.md`):
51.0 BG, THB cost ฿3,420,203 (avg ฿67,063/BG at eff. fx 32.18),
parity mark ฿59,421/BG, GATA floor ฿60,750/BG, machinery state HOLD.

**USDTHB leg (THB cost basis):**
> "FX-intervention events carry no reliable post-event drift signal
> in our data — BOT doesn't publish intervention dates, and the
> detected-proxy 'signal' is generic extreme-move mean reversion,
> not intervention alpha. The stated-confirmed episodes (n=5) are
> too thin to condition on. Advisory: do not time THB-basis
> decisions around suspected BOT intervention days; the leg's P&L
> driver remains the broad USDTHB trend (currently ~34.2, a tailwind
> vs the 32.18 cost basis), not event timing. If BOT ever publishes
> an intervention series, this class re-opens."

**XAU leg (gold price):**
> "Central-bank buying regime does not condition XAU returns in our
> favor — high CB-demand quarters actually show *lower* mean returns
> and *lower* vol (defensive-bid pattern, permutation-null overall).
> The post-2022 buying surge is real but our reserves-diff proxy
> understates it; even so, no exploitable regime split survives
> era-split + permutation. Advisory: the XAU leg's recovery case
> rests on the existing gold theses (jump-hazard, flow, regime
> map) — CB-demand headlines are narrative support, not a timing
> or sizing input. Current heavy-CB-demand regime argues for
> *lower* near-term vol, which mildly favors holding through
> noise rather than adding on CB headlines."

---

## Artifacts

- Report: this file.
- Preregs: `research/prereg/fx_intervention.yml`,
  `research/prereg/gold_politics.yml`.
- Pipeline: `research/event_pipeline.classes.yml` rows updated
  (fx_intervention: m1p1/m1p5/m1p21 + SET extra_asset; gold_politics
  harvest note); outputs
  `experiments/fdi-sector-impact/data/event_pipeline_fx_intervention.{csv,json}`.
- Store: `experiments/event-store/events/fx_intervention.jsonl` (40 rows).
- Scripts: `experiments/gold-thb-usd-causality/research/
  fx_intervention_harvest.py`, `gold_cb_regime.py`.
- Data (gitignored): `data/fx_intervention_episodes.csv`,
  `data/gold_cb_quarterly.csv`, `data/gold_cb_regime.json`,
  `data/wgc/cbd_qtd_full_2026-12-19.json`, `data/wgc/gdt_pages/`.
- Taxonomy: `docs/ssot/event-taxonomy.yml` rows updated
  (fx_intervention→MONITOR n=40; gold_politics→NULL n=0 regime).
- Coverage: `docs/ssot/generated/event-coverage.yml` regenerated
  (28 classes, 19 verdict).

## Follow-ups worth carding

1. **gold_politics event shard** — announcement-level CB gold events
   (PBoC/CB announcements, sanctions-driven repatriation) remain
   unharvested; the regime verdict doesn't cover event CAR.
2. **WGC demand series proper** — scrape GDT quarterly pages
   systematically (2020+ feasible; pre-2020 needs FY PDFs) or get
   WGC creds to pull the gated "Changes" xlsx for the true
   reported+estimated demand series.
3. **BOT net-FX page watch** — if BOT extends "Net Foreign Exchange
   Operations" beyond the single 2026-H1 figure, re-run the harvest
   on stated data.
