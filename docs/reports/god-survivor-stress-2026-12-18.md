# God-survivor stress test — registry candidates under honesty checks — 2026-12-18

Card: `god-survivor-stress-test-batch` (OPS-0112). Read-only robustness
stress on the four surviving registry candidates — **no new variant
screens** (N=1,119+ DSR bar; forward OOS marks land Feb/Mar 2027).
Frozen parameters throughout: sensitivity is *measured*, never retuned.

Machine-readable artifacts: `docs/reports/god-survivor-stress-2026-12-18/`
(`a1_gate_honesty.json` + monthly CSV, `a2_borrow_realism.json` + 5
monthly replays, `a3_vi-quality-value.json` + quarterly returns,
`a4_survivor-correlation.json` + quarterly panel, `*-summary.json`).
Eval code: `experiments/gold-thb-usd-causality/research/god_survivor_stress.py`
(reuses `set_sector_rotation.py`, `set_ls_short_coverage.py` conventions,
`set_sector_ls.py` basket math, and the committed VI book JSON).

**Data window note:** panels rsynced from tony-dell run through
2026-12-17, three trading days past the canonical evals (2026-12-14).
Gated mom12 tercile reproduces the live ledger exactly
(+358.72% / Sharpe 0.55 / maxDD −44.1%, n=239 months 2007-02→2026-12);
ungated +329.4% vs canonical +330.2% (window edge only).

## Verdicts (one line each)

| # | Candidate / question | Verdict |
|---|---|---|
| A1 | sector-mom12 regime6m gate | **fragile (gate) / robust (signal)** — gate uplift inconsistent OOS-style; mom12 edge survives all 9 param cells |
| A2 | sector-mom12-ls borrow realism | **fragile → parity** — net ~0.50–0.53 Sharpe under real borrow + inventory mask ≈ LO 0.55; dies only at ~14.5%/yr borrow |
| A3 | vi-quality-value | **insufficient-data** — 18 quarterly obs, PIT-leg Sharpe 0.09; universe/scorer sensitivity huge; no single-period dependence |
| A4 | survivor correlation | **directional** — sm↔LS corr 0.47–0.75 (not diversifying); MAI diversifies; naive 4-way EW Sharpe ~0.06 on common window |

---

## A1 — sector-mom12 gate honesty

**Question:** the regime6m gate (SET trailing-6m > 0) was *selected*
in-sample on the same 2007→2026 window. Does its edge survive
walk-forward / purged-block evaluation, or is it selection bias?

**Method:** identical walk-forward bucket-sort engine
(`generalized_sorts`), group-EW returns, 0.15% cost on the gated weight
path (close/reopen charged honestly). Variants per month: **ungated**
(always invested — for a long-only book this *is* always-on),
**gated** (regime6m), baselines SET buy-hold and EW-all-PIT.
Sub-periods = 5y blocks + halves; folds = 6 contiguous ~40-month
windows (the honest-OOS read: each fold's gate decision uses only
trailing data, exactly as live).

### Full sample, mom12 tercile (the registered expression)

| variant | total% | CAGR% | Sharpe | maxDD% | hit |
|---|---|---|---|---|---|
| ungated (always-on) | 329.4 | 7.64 | 0.44 | −58.9 | 0.556 |
| **gated regime6m** | **358.7** | **8.00** | **0.55** | **−44.1** | 0.339 |
| SET buy-hold | 120.1 | 4.07 | 0.31 | −55.7 | 0.569 |
| EW-all-PIT | 55.2 | 2.24 | 0.21 | −63.0 | 0.523 |

Gate uplift: mean monthly return difference **−0.083%/mo (t=−0.28,
ns)** — per-month the gate adds nothing. On the full sample it still
"wins" (+358.7% vs +329.4%, Sharpe +0.11, maxDD 15pp smaller) purely
by sitting out the 2022 bear leg — which is exactly the kind of
in-sample-favorable regime timing the fold analysis below tests.

### Sub-periods (5y blocks, gated − ungated Sharpe)

| block | ungated | gated | uplift | SET BH |
|---|---|---|---|---|
| 2007–2011 | 0.58 | 0.86 | **+0.28** | 0.49 |
| 2012–2016 | 0.98 | 0.98 | 0.00 | 0.68 |
| 2017–2021 | 0.29 | 0.15 | **−0.14** | 0.17 |
| 2022–2026 | −0.32 | −0.14 | **+0.18** | −0.12 |
| h1 2007–2016 | 0.74 | 0.91 | +0.17 | 0.53 |
| h2 2017–2026 | 0.03 | 0.01 | −0.02 | 0.04 |

### Walk-forward folds (6 × ~40mo)

Uplift positive in **3/6 folds**, mean **+0.03 Sharpe**, range
**−0.83 to +0.61**. Worst fold 2020-05→2023-08: gate sat out the
post-COVID momentum recovery *and* whipsawed 2022 (gated −0.10 vs
ungated +0.73). Best fold 2023-09→2026-12 (+0.61) is the most recent —
i.e. the gate's reputation rests heavily on the last 3 years.

### Parameter sensitivity (gate uplift in Sharpe points)

| lookback | tercile | quintile |
|---|---|---|
| mom9 | +0.11 (0.39→0.50) | +0.11 (0.37→0.48) |
| mom12 | +0.11 (0.44→0.55) | +0.08 (0.59→0.67) |
| mom18 | +0.15 (0.39→0.54) | +0.14 (0.44→0.58) |

The **ungated** edge is robust: Sharpe 0.37–0.59 across all 6 cells,
every cell beats both baselines, best cell (mom12-quintile ungated
+753.7%/0.59) *beats its own gated variant on total return* (gate cuts
total to 615% for DD −28% vs −58%). mom12-tercile is not a knife-edge
parameter choice — but neither is the gate's benefit consistent.

**Verdict: fragile (gate) / robust (signal).** The regime6m gate's
in-sample-selected Sharpe uplift does **not** survive honest
fold-wise evaluation (3/6 positive, mean ≈ 0, one −0.83 fold) — treat
the gated +358.7%/0.56 scorecard as *upper bound*. The underlying
sector-momentum signal is genuinely robust across lookbacks and bucket
counts and beats baselines ungated. This matches the registry's own
execution_notes ("the ungated fine mom12 is the cleaner claim") —
forward OOS ledger remains the arbiter; no registry change needed.

---

## A2 — sector-mom12-ls borrow realism

De-risks the OPS-0100 paper ledger *before* it accumulates. Two
questions: (a) at what borrow rate does the LS edge die; (b) what does
the DECIDED short expression (SBL basket + SSF fill-ins, same-sector
substitution) do to net Sharpe under real inventory constraints?

### (a) Breakeven borrow — on the committed v2 stock-level ledger

`docs/reports/ls-v2-v2_realborrow.csv` (239 months, 2007-02→2026-12;
borrow fee linearly rescaled, all other costs held fixed):

| borrow %/yr | total% | CAGR% | Sharpe | maxDD% |
|---|---|---|---|---|
| 0.0 | 349.9 | 7.89 | 0.69 | −22.9 |
| 1.0 | 302.8 | 7.29 | 0.64 | −24.1 |
| 2.0 | 260.5 | 6.69 | 0.60 | −25.8 |
| **3.5 (base)** | **205.3** | **5.80** | **0.53** | **−28.3** |
| 5.0 | 158.4 | 4.91 | 0.46 | −30.8 |
| 7.5 | 95.7 | 3.45 | 0.34 | −34.7 |
| 10.0 | 48.1 | 2.00 | 0.22 | −38.3 |
| 15.0 | −15.3 | −0.84 | −0.01 | −45.2 |
| 20.0 | −51.7 | −3.61 | −0.25 | −57.5 |

- **Sharpe = 0 at ≈14.5%/yr borrow** — the edge is not fragile to fee
  level; Thai SBL quotes (~2–6%) sit far below breakeven.
- **Sharpe = LO-parity 0.55 at ≈3.0%/yr** — and the *actual* 3.5% quote
  already lands at 0.53. The LS-vs-LO Sharpe question is decided by
  ~50bp of borrow fee, not by model risk. Jan-2027 SBL tightening is
  the live watch item (v2 report flagged the same).

### (b) Constrained replay — borrow-inventory mask

My replay is a *simpler* engine than v2 (no cover-on-demotion, no
CA/uptick rules, sector-level baskets) — it isolates the variable v2
left as caveat #2: **does the short leg actually have borrowable
names?** Borrowable sets (current snapshots, NOT PIT — optimistic
upper bound on historical availability):

- `sbl_only`: Bualuang SBL list 2026-12-04 → **186 names**
- `sbl_u_ssf`: ∪ TFEX SSF underlying list 2026-12-18 (124 names,
  new file `research/set_ssf_kasikorn_2026-12-18.txt`) → **191 names**

Substitution per the DECIDED expression: within each bottom-tercile
sector, EW-renormalize over borrowable members (member-level next-best).
Two residual policies when a *whole sector group* has zero borrowable
names: `drop` (short notional shrinks — avg deployed 0.895) vs
`redistribute` (surviving groups absorb weight, notional stays 1.0).
Costs: 0.15% stock-level turnover both legs + 3.5%/yr borrow on
deployed short notional.

| replay | net Sharpe | net total% | gross Sharpe | avg deployed | partial-short months |
|---|---|---|---|---|---|
| unconstrained validation | 0.53 | +211.4 | 0.78 | 1.00 | 0% |
| sbl_only **drop** | **0.50** | +193.8 | 0.73 | 0.895 | 35% |
| sbl_u_ssf drop | 0.50 | +199.0 | 0.73 | 0.895 | 35% |
| sbl_only redistribute | 0.36 | +117.0 | 0.61 | 1.00 | 0% |
| sbl_u_ssf redistribute | 0.37 | +123.2 | 0.62 | 1.00 | 0% |

Findings:

1. **Unconstrained validation ≈ v1**: gross Sharpe 0.78 vs v1's
   published 0.75 — the stock-level reconstruction is faithful;
   net-of-real-borrow 0.53 lands exactly on v2's 0.53 despite lacking
   v2's cover-on-demotion/CA rules (those roughly offset).
2. **Borrow inventory costs ~0.03 Sharpe** (0.53→0.50) under the drop
   policy — immaterial vs the v1→v2 realism gap (0.75→0.53). ~0.53
   uncovered sector-groups per invested month (avg); 35% of invested
   months have ≥1 fully-unborrowable bottom-tercile sector.
3. **SSF fill-ins add ~nothing for this basket**: union adds only 5
   net-new names (SSF underlyings are large caps already in SBL), and
   bottom-tercile short candidates are laggards — deployed/coverage
   stats are *identical* to 4 decimals. The DECIDED "SSF/ETF fill-in"
   clause is harmless but decorative for mom12-ls specifically.
4. **Drop > redistribute by 0.14 Sharpe** — counterintuitive but
   honest: forcing full short notional into borrowable sectors
   *hurts* (gross 0.61–0.62 vs 0.73). The unborrowable groups were not
   the duds. Policy choice matters more than inventory depth; the
   DECIDED expression should specify the empty-group residual —
   flagged for the OPS-0100 ledger spec.

**Verdict: fragile → parity.** Under every realistic borrow
assumption the LS book lands at net Sharpe ≈0.50–0.53 vs LO gated
0.55 — Sharpe parity with ~16pp better maxDD (−28 to −32% vs −44%).
v1's 0.75 was a group-level modeling artifact (v2's own conclusion,
now independently confirmed including the inventory dimension).
Registry `sector-mom12-ls` stays **candidate** — status_reason
already records parity-pending-OOS; this stress adds the borrow-mask
quantification, not a status change. Forward LS ledger is the arbiter.

---

## A3 — vi-quality-value sensitivity

Source: `docs/reports/edge-exhaust/vi-th-pit-book-tr-2026-12-15.json`,
canonical `pit:v1abs` leg (live `vi-paper.py` selector on TRUE PIT TH
universe, TR prices, 150d publish lag) — **18 quarterly obs,
2022Q2→2026Q4, last is a stub** (~17 usable). This is the honest leg;
`current80` legs are survivorship-biased references.

### Sim-level sensitivity (same 18 quarters, different universe/scorer)

| leg | total% | CAGR% | Sharpe | maxDD% | excess vs bench |
|---|---|---|---|---|---|
| **pit:v1abs (canonical)** | **−0.2** | −0.04 | **0.09** | −47.2 | +10.4pp |
| pit:rank | +36.4 | 7.22 | 0.48 | −26.9 | +47.0pp |
| current80:v1abs | +61.8 | 11.39 | 0.70 | −25.9 | +32.2pp |
| current80:rank | +56.6 | 10.59 | 0.68 | −27.5 | +27.1pp |

The universe definition alone swings Sharpe 0.09→0.70 and the scorer
swing adds another 0.39 on the PIT leg — **the PIT book's edge is
entirely scorer-dependent and statistically indistinguishable from
zero** (quarter hit-rate 0.722 is the only positive sign, driven by
small wins vs bench). This is consistent with the registry's
`incubate-paper` status and the live kill criteria.

### Sub-period splits (pit:v1abs book vs bench)

| window | n q | book% | bench% | excess pp | hit |
|---|---|---|---|---|---|
| 2022H2–2024H1 | 7 | −17.9 | −14.3 | −3.5 | 0.286 |
| 2024H2–2026 | 11 | +21.5 | +4.4 | +17.1 | 0.636 |
| 2022–2023 | 5 | −16.6 | −8.8 | −7.8 | 0.400 |
| 2024–2025 | 8 | −13.4 | −21.9 | +8.5 | 0.250 |
| 2026 YTD | 5 | +38.2 | +25.5 | +12.7 | 1.000 |

All the PIT-book profit is **2026 YTD** (+38% in 5 quarters, hit 5/5);
2022–2025 was flat-to-negative absolute. Positive excess in 2024–25
came from *losing less* than bench, not making money.

### Concentration

- 200 selection slots → **40 unique names**, ~11 names/quarter;
  14 names appear in ≥25% of quarters. Top-5 by slots: BCP 8.0%,
  RCL/AP 7.0% each, TOP 6.5%, PTTEP 6.0% — large-cap quality tilt,
  no single-name dominance (max 8% of slots).
- **Sector slots** (current snapshot): ENERG 31.5%, PROP 19.5%,
  TRANS 14.0% → top-3 = **65%** of all selections across 16 sectors.
  The book is effectively a 3-sector quality bet — sector
  concentration is the real concentration risk, not single names.
- **Single-period dependence:** leave-one-quarter-out totals range
  −18.7% to +25.8% vs full −0.2% — removing any single quarter leaves
  the book negative-to-flat; the 2026-Q3/Q4 ramp is load-bearing for
  the *positive* read but no single quarter fabricates the edge.
  The honest statement: **the edge is thin everywhere, and what
  exists is recent**.

**Verdict: insufficient-data.** 18 obs cannot support a Sharpe claim;
the PIT leg is ~zero with scorer/universe sensitivity larger than the
effect. Keep `incubate-paper`; the shadow-variant race (rank scorer)
is already the right experiment — this stress adds the sector-
concentration fact (top-3 sectors = 65% of slots) for the record.

---

## A4 — survivor correlation

Are the survivors actually diversifying? Monthly net returns
(eq-implied; sector-mom12 `port_ret_mo` is gross — corrected), common
window **2015-07→2026-12, n=138** (bounded by MAI ledger start);
quarterly window **2022Q3→2026Q4, n=18** (bounded by VI book).

### Monthly correlations (n=138)

| | sector-mom12 | mom12-ls | mai-dual-mom |
|---|---|---|---|
| sector-mom12 | 1.00 | **0.47** | 0.19 |
| mom12-ls | 0.47 | 1.00 | −0.16 |
| mai-dual-mom | 0.19 | −0.16 | 1.00 |

Monthly Sharpes on this window: sm 0.14, LS 0.33, MAI 0.52 — note the
common window is the *hard* recent regime (sm full-sample 0.55→0.14;
2022+ sm is −0.08), so these are regime-conditional reads.

### Quarterly correlations (n=18, incl. VI)

| | sm | LS | MAI | VI |
|---|---|---|---|---|
| sector-mom12 | 1.00 | **0.75** | 0.19 | 0.53 |
| mom12-ls | 0.75 | 1.00 | 0.15 | 0.21 |
| mai-dual-momentum | 0.19 | 0.15 | 1.00 | **−0.43** |
| vi-quality-value | 0.53 | 0.21 | −0.43 | 1.00 |

sm↔LS correlation *rises* to 0.75 quarterly — the two sector books are
the same bet (LS ≈ sm minus beta plus short leg); treating them as
diversifiers double-counts sector momentum. MAI is the real diversifier
(ρ≈0.15–0.19 vs both SET books, −0.43 vs VI). VI correlates 0.53 with
sm — its quality-value picks overlap the momentum leadership names.

### Combined portfolio (naive EW, quarterly, n=18)

+0.69% total, CAGR 0.16%, **Sharpe 0.06**, maxDD −13.7%. Diversification
works on *risk* (maxDD roughly halves vs typical single leg) but the
common 2022→2026 window was flat-to-negative for three of four legs —
there was little return to diversify. Thin-sample caveat applies.

**Verdict: directional.** The "3 survivors" are **not** three
independent bets: mom12 and mom12-ls share ~0.5–0.75 correlation
(same signal, different packaging); MAI is the only true diversifier;
VI adds a weakly-correlated but data-starved fourth leg. Portfolio
construction should weight MAI ≫ the SET sector complex, and the LS
book should be justified on drawdown/implementation grounds — not as
diversification.

---

## Registry impact

**No `status_reason` changes.** Reviewed all four candidates:

- `sector-mom12` (incubate-paper): A1 *confirms* the existing
  execution_notes framing (gate = in-sample selection; ungated is the
  cleaner claim) and quantifies it — no status change.
- `sector-mom12-ls` (candidate): A2 confirms v2's parity conclusion
  *and* adds the borrow-inventory dimension (net ~0.50 under the
  DECIDED expression) — still "forward OOS is the arbiter", already
  recorded. Not a material change → flag on card instead.
- `vi-quality-value` (incubate-paper): A3 confirms insufficient-data;
  status already correct.
- `mai-dual-momentum` (incubate-paper, wave_1): untouched by stress;
  A4 actually *strengthens* its diversification case.

## Follow-ups surfaced (for the board, not actioned here)

1. **OPS-0100 LS ledger spec**: specify the empty-group residual —
   `drop` beat `redistribute` by 0.14 Sharpe in-sample; the DECIDED
   expression memo doesn't pin this down.
2. **SSF fill-in clause is decorative for mom12-ls** (5 net-new
   names, zero coverage delta) — keep for other baskets, drop the
   expectation here.
3. SBL fee drift watch: LS Sharpe crosses LO parity at ~3.0%/yr borrow;
   Jan-2027 tightening could flip the sign — the forward ledger should
   record the borrow quote assumption per month.
4. VI book: scorer choice (v1abs vs rank) swings PIT Sharpe 0.09→0.48 —
   the shadow-variant race is the right arbiter; consider a sector-cap
   rule given top-3 sectors = 65% of slots.

## Reproduce

```
# worktree with lab data (rsync data/ from tony-dell — see
# docs/reports/set-sector-ls-v2-2026-12-18.md §Reproduce)
cd experiments/gold-thb-usd-causality
python3 -m venv .venv && .venv/bin/pip install pandas numpy
.venv/bin/python research/god_survivor_stress.py \
    --data data --out ../../docs/reports/god-survivor-stress-2026-12-18
# ~12s; A3/A4 alone: --skip-panels
```

Sources: `set_sector_rotation.py` / `set_ls_short_coverage.py` /
`set_sector_ls.py` (conventions), `set-sector-ls-v2-2026-12-18.{md,json}`
+ `ls-v2-v2_realborrow.csv` (v2 ledger), `set-ls-short-coverage-2026-12-18`
(coverage), `set-short-leg-feasibility-2026-12-18.md` (DECIDED
expression), `trading-strategy-eval/sector-mom12/scorecard.json` +
BoP ledger, `edge-exhaust/vi-th-pit-book-tr-2026-12-15.json`,
`ledger_mai-dual-momentum.csv`, `strategy-registry.json`.
