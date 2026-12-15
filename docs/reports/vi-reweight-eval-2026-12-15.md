# VI score reweight — candidate evaluation + survivorship check (2026-12-15)

Card `vi-score-reweight-evidence-based` (OPS-2441). Evidence run for the
proposal to reweight production vi-score toward the factors that
carried edge in `vi-eval-2026-12-14.md`. **No production change made** —
this is the gate evaluation the card spec requires.

## What was run

- `scripts/vi-evaluate.py` gained a `component_weights` override for
  `two_level` strategy specs (explicit comp->weight map; zero/negative
  entries dropped; malformed entries skipped). ~30 lines, no change to
  existing strategies — `drop_components` behavior is unchanged.
- Two candidate skills registered under `skills/` (skill-gym schema):
  - `skill-vi-reweight-b` — card option (b): valuation 30 / owner 20 /
    balance_sheet 20 / moat 15 / profitability 15 / consistency 0.
  - `skill-vi-no-consistency` — minimal slice-2 candidate: vi-v1 minus
    ONLY the consistency pillar (its net-excess CI was the only one
    entirely negative in slice 2).
- Full harness re-run on tony-dell exec caches via a temp root
  (`/tmp/vi-eval-cand`, data symlinked — live checkout untouched):
  80-name TH universe, **tuning window only = 10 quarterly score dates
  (2022-06-30..2024-09-30)**. The trailing 8 quarters
  (2024-12-31..2026-09-30) are the sealed OOS holdout — not evaluated
  here by design (slice-5 protocol; see docs/kb/skill-gym.md).
  Artifacts: `vi-eval-cand-2026-12-15.{json,md}` (this dir).

NOTE on window: the first scoreboard (12-14) predates the seal and
covered all 18 dates. This run covers the 10-date tuning window, so
absolute numbers differ from that report; all comparisons below are
identical-footing within this run.

## Tuning-window results (net excess CAGR @0.15% cost; slice-2 bootstrap)

| strategy | IC12 | excess net | excess CI [p5,p95] | vs random diff CI | vs vi-v1 diff CI | gate: CI>0 vs random? |
|---|---|---|---|---|---|---|
| dividend-owner | 0.188 | **+14.1%** | [+7.4,+22.0] | [+4.2,+20.4] | [+2.8,+12.6] | YES (sign p 0.34) |
| vi-v1-no-quality (option a) | 0.229 | +10.6% | [+5.9,+15.4] | [+0.6,+16.2] | [+0.5,+6.9] | **YES — only candidate** |
| skill-vi-no-consistency | 0.222 | +9.9% | [+6.4,+13.5] | [-0.3,+16.0] | [-0.9,+8.0] | marginal (p5 −0.3%) |
| skill-vi-reweight-b (option b) | **0.239** | +9.0% | [+5.9,+12.1] | [-0.4,+13.8] | [-1.7,+6.4] | **NO — CI crosses 0** |
| vi-v1 (production) | 0.213 | +6.7% | [+1.2,+12.4] | [-3.1,+12.2] | baseline | no |
| random-control | 0.033 | +1.8% | [-4.3,+9.3] | baseline | — | — |

Read against the card's gate ("margin-over-random improvement with
slice-2 bootstrap CI lower bound > 0"):

- **Option (a) vi-v1-no-quality is the only candidate that passes** on
  the tuning window: best risk-adjusted excess among vi variants, CI
  excludes zero vs BOTH vi-v1 and random.
- **Option (b) skill-vi-reweight-b has the best IC12 (0.239) but fails
  the gate**: its excess CI vs random is [-0.4%, +13.8%] — the
  profitability+moat tilt buys rank correlation without buying net
  excess (net +9.0% < no-quality +10.6%). Keeping dead-ish pillars at
  30% combined weight dilutes the carriers, same disease as vi-v1.
- skill-vi-no-consistency is directionally right (+9.9% vs vi-v1
  +6.7%) but its vs-random CI p5 sits at −0.3% — one bad bootstrap
  draw from failing. It is a strict subset of option (a)'s evidence.
- Caveat carried over: DSR for every row < 0.95 (best 0.69) — with 17
  trials in this run nothing is decision-grade by the full bar; the
  card's CI>0 gate is the operative check and only (a) passes it.

## Survivorship check — dividend-owner's missing 2025 decay

Question from the card: is dividend-owner's flat IC through 2025
(+0.21/+0.18/+0.23/+0.22 by year in the 12-14 report) a survivorship
artifact?

Evidence assembled (no new simulation needed — sibling studies already
bounded this):

1. **Bench channel favors the strategy, not against it.** The eval
   benchmark is the equal-weight mean of all fetched (Yahoo-covered)
   names. The PIT-universe audit
   (`edge-exhaust/pit-universe-delisted-2026-12-15.md`) found 12
   delisted/dark names (3.6% of candidate-quarters) whose price paths
   are mostly BAD (SABUY −20.7%/qtr mean, KEX −20.9%, STARK −29.5%,
   BSRC −15.2%; only DTAC/MAKRO/INTUCH acquisitions were positive).
   Including them in a PIT benchmark makes the bench WORSE
   (−27.6% vs −25.6% measured) → measured excess is if anything
   **understated** ~2pp, not flattered.
2. **Pick channel is bounded.** Dark names have no Yahoo fundamentals,
   so no scorer in this framework could ever select them — they were
   excluded from signal AND bench symmetrically. In a live PIT system
   with SET filings they could be picked; the pit-book study's
   book-contamination scenarios bound that residual at ~1–3pp expected
   (v1abs) / ~3pp (rank), worst-case adversarial only.
3. **Component-level corroboration.** The cohort-decay study
   (`edge-exhaust/vi-cohort-decay-2026-12-15.md`) shows the owner
   component and raw `div_yield_ttm` metric held IC through 2025+
   (0.226→0.220 comp, 0.264→0.245 metric) while quality pillars went
   negative — the non-decay is a property of the dividend signal, not
   of the composite's survivorship composition.
4. Direction of any residual bias is ambiguous but small: delisted
   value-trap payers (if any paid dividends pre-delisting) would have
   been picked and crashed → could OVERSTATE excess by low-single-pp;
   the dominant measured channel (bench) goes the other way.

**Verdict: dividend-owner's 2025 non-decay is not explainable as a
survivorship artifact.** Residual bias bounded ~1–3pp either direction;
the signal-level evidence (per-date component ICs) is unaffected by
universe composition at the component level.

## Recommendation

- **Adopt option (a): vi-v1-no-quality weights** (drop
  profitability+consistency+moat; renormalized balance 40 / owner 20 /
  valuation 40) as the production candidate — it is the only variant
  passing the card's CI>0-vs-random gate on the tuning window, matches
  the cohort-decay forensic verdict, and is the simplest change
  (three components dropped, zero new machinery).
- Option (b) explicit reweight is NOT supported — registered as
  `skill-vi-reweight-b` for the record; its IC is highest but net edge
  is not distinguishable from random at p5.
- Consistency pillar: dead on every measure (negative IC12, negative
  quintile spread, negative net-excess CI) — drop in all variants.
- Production cutover still gated on: (1) sealed-OOS pass by the monthly
  vi-eval-refresh job once the new skills accumulate sealed-window
  verdicts, (2) vi-paper.py paper-tracker quarters, per the card's
  "NO real money" constraint. This dispatch changes no production
  scoring.

## How to verify

- `python3 scripts/vi-evaluate.py --strategy skill-vi-reweight-b,skill-vi-no-consistency,vi-v1-no-quality,vi-v1,random-control`
  on a host with `data/vi-backtest` caches (tony-dell) reproduces the
  tuning-window table (panel cache makes it ~1 min).
- Skill specs: `skills/vi-reweight-b.yml`, `skills/vi-no-consistency.yml`.
- Harness diff: `scripts/vi-evaluate.py` (`_component_weights` +
  `component_weights` spec key).
