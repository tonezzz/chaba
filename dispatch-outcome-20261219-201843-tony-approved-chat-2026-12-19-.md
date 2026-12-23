# Dispatch outcome — lab-fx-intervention-gold-politics

**Card:** lab-fx-intervention-gold-politics (ref OPS-2721), Tony-approved chat 2026-12-19.
**Result:** both legs studied and verdicted. Commit `d5d423c08c3` on dispatch branch (10 files, +1081/−59). Report: `docs/reports/fx-intervention-gold-politics-2026-12-19.md`.

## What was found

**LEG A — FX intervention → verdict MONITOR (thin).** BOT publishes no
intervention dates/amounts: bot.or.th net-FX page carries a single
2026-H1 aggregate; apigw.bot.or.th dead (OPS-2670); IMF WPFXI
key-gated. Harvest (`fx_intervention_harvest.py`) built a DXY-residual
detector + 6 press-confirmed windows → 40 episodes (2015–2026) in
`experiments/event-store/events/fx_intervention.jsonl`. Pipeline:
USDTHB m1p21 mean −0.66%, p=0.047 era-stable = mechanical PROMOTE —
but decomposition shows it's detection-selection mean reversion on
`price_signature` rows; `stated_confirmed` subset (n=5) shows +0.20%
and no reliable drift. SET index NULL all windows. Taxonomy records
MONITOR: do not trade the proxy signal; re-open only if BOT publishes
an intervention series.

**LEG B — CB gold-buying regime → verdict NULL.** Key discovery: gold.org
xlsx downloads are auth-gated, but the goldhub central-bank dashboard's
backing API `fsapi.gold.org/api/cbd/v11/charts/getPage` is OPEN —
quarterly official gold tonnes, 123 countries, 2000Q4–2025Q4. CB net
demand built as QoQ reserves diff (`gold_cb_regime.py` →
`data/gold_cb_quarterly.csv`). Honest caveat: reserves-diff misses WGC's
unreported-buying estimate (411t vs published 1,136t in 2022), so
post-2022 regime labels are conservative. XAUUSD n=100 quarters:
high-demand tercile +1.0%/qtr & 14.8% ann. vol vs low +3.7% & 18.2% —
INVERTED vs the bullish hypothesis; permutation p=0.125 all-sample,
era-unstable. XAU-THB leg same shape. CB buying reads as a defensive/
contrarian regime marker, not a tailwind.

**Book relevance** section in the report carries draft advisory text
for both 51BG legs (no position changes): USDTHB leg — don't time
THB-basis decisions around suspected intervention days; XAU leg — CB
demand headlines are narrative support, not a sizing/timing input, and
the heavy-demand regime mildly favors holding through noise.

## How to verify

- Report: `docs/reports/fx-intervention-gold-politics-2026-12-19.md` (both verdicts + book-relevance + negative results).
- Preregs committed before scoring: `research/prereg/fx_intervention.yml`, `research/prereg/gold_politics.yml`.
- Pipeline output: `experiments/fdi-sector-impact/data/event_pipeline_fx_intervention.json` (gitignored); rerun via `/home/tony/CascadeProjects/trade/venv/bin/python research/event_pipeline.py --class fx_intervention`.
- Store: `experiments/event-store/events/fx_intervention.jsonl` (40 rows); episodes CSV `experiments/gold-thb-usd-causality/data/fx_intervention_episodes.csv`.
- Regime: `experiments/gold-thb-usd-causality/research/gold_cb_regime.py` → `data/gold_cb_regime.json`; raw WGC JSON `data/wgc/cbd_qtd_full_2026-12-19.json`.
- Taxonomy rows updated (fx_intervention MONITOR n=40; gold_politics NULL n=0 regime); `docs/ssot/generated/event-coverage.yml` regenerated (28 classes, 19 verdict).
- Trail: `docs/ssot/jobs/lab/2026-12-19-fx-intervention-gold-politics.yml`.

## spec_coverage

- item: "LEG A — harvest BOT intervention episodes (BOT publishes FX intervention data; check apigw.bot.or.th + press releases)"
  status: done
  note: "Negative finding documented — BOT publishes no intervention dates; detection-proxy harvest + press-confirmed windows committed (40 episodes)."
- item: "LEG A — event study USDTHB CAR-equivalent 1d/5d/21d + SET index reaction"
  status: done
  note: "Pipeline run on USDTHB + SET series, windows m1p1/m1p5/m1p21, placebo B=400; results + honest decomposition in report."
- item: "LEG A — report n plainly; note pre-2014 coverage"
  status: done
  note: "n=40 reported; usd_thb.csv 2014-11+ coverage caveat documented."
- item: "LEG B — WGC quarterly CB demand series + regime split vs weak"
  status: done
  note: "fsapi.gold.org open API discovered (xlsx gate bypassed); reserves-diff proxy with published-figure cross-check; regime study n=100 quarters."
- item: "LEG B — cross-check vs XAU USD/THB legs"
  status: done
  note: "Both legs tested; XAU-THB inherits USD result + small USDTHB offset; documented in report."
- item: "METHOD — prereg → era-split → placebo; reuse event_pipeline where it fits, adapt honestly for regime"
  status: done
  note: "Two prereg files committed pre-scoring; pipeline used for fx_intervention, custom permutation regime study for gold_politics (documented why)."
- item: "Report with both verdicts + required book-relevance section (draft advisory, no position changes)"
  status: done
  note: "docs/reports/fx-intervention-gold-politics-2026-12-19.md incl. 51BG USDTHB + XAU advisory text."
- item: "Taxonomy rows updated; coverage regenerated; negative results documented"
  status: done
  note: "Both taxonomy rows verdicted; event-coverage.yml regenerated; BOT/WGC/IMF data gaps all documented as findings."

## lessons:

- gold.org goldhub dashboard's backing JSON API (fsapi.gold.org `/api/cbd/v11/charts/getPage`) is open and unauthenticated even though xlsx downloads are login-gated — check dashboard network calls before declaring a WGC dataset unavailable.
- Selecting event-study anchors on |residual| ≥ threshold mechanically imports mean-reversion: decomposition by event subtype (detection-proxy vs press-confirmed) is what separates signal from selection artifact.
- IMF WPFXI (Adler FXI) is the canonical intervention dataset but data.imf.org API is Akamai-403 and api.imf.org requires an SDMX key — not a quick path.
- WGC "central bank demand" ≠ reserves diff: post-2022 unreported-buying estimates dominate published totals; reserves-diff proxy understates ~2-3x — label regimes conservatively.
- BOT net-FX-operations page publishes only the latest half-year aggregate; no history, no dates — treat BOT intervention as a stated-window problem, not a series.
