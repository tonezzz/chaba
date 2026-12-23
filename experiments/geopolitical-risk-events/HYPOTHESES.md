# Hypothesis battery — pre-registered (Phase 1, OPS geo-study)

Registered 2026-12-19 BEFORE any event-study run. Each hypothesis fixes:
claim, operationalization, control, kill criterion. Results are reported
per-hypothesis with CIs; nothing is dropped for being null.

## Shared machinery (reuse tech-shock, OPS-2490)

- Market-model CAR: estimation [-60,-11], event windows pre10/day0/
  m1p1/m5p1/m5p5/m5p20/m5p60 — same as `experiments/tech-shock-events/
  event_study.py`. For SET names: SET index (^SET.BK) as market model;
  US names: SPY. Events timestamped to the *local* trading calendar of
  the measured exchange — a Middle-East event hits SET next morning.
- Anticipation window is mandatory (rubric): pre10 is the primary
  leakage check, day0 secondary.
- Controls: (a) random-pair placebo (same window, random non-exposed
  names), (b) sector peers of the exposed name (is it the event or the
  sector?), (c) DSR-style multiple-testing deflation across the battery
  — 7 hypotheses × ~6 windows ≈ 42 cells; report the deflated bar, not
  the nominal t.
- Confound note: geopolitical events co-move with oil/USD/THB/risk-off.
  CAR is market-model only — a "significant" CAR that vanishes under
  an oil+USD control regression is reported as factor-beta, not event
  alpha.

## H1 — mapping validity (the load-bearing hypothesis)

- **Claim:** companies with `geopolitical_beta >= 2` and a matching
  `exposure_channels` entry show |CAR| > placebo on severity>=2 events
  in the relevant geography; `geopolitical_beta <= 1` names do not.
- **Test:** rank correlation (Spearman) between beta score and
  |CAR_m5p5| across all catalog events × pilot companies; plus a
  exposed-vs-unexposed t-test on severity>=2 subsample.
- **Kill:** if H1 fails, the exposure matrix is decorative — Parts 2-4
  stop and the study reports "exposure mapping does not predict
  sensitivity" as the finding.
- **Power caveat:** pilot n=5 companies is a schema test, not a test —
  H1 is formally evaluated only after the matrix scales to >=30 names.

## H2 — sanctions transmit to targeted-country firms

- **Claim:** firms in a sanctioned country/sector underperform global
  sector peers in m5p20+ after a `sanctions_export_controls` event
  (listing date, not effective date).
- **Test:** event CAR of exposed names minus matched global peers
  (same sector, non-exposed geography); sign test across events.
- **Kill:** <5 usable sanctions events in catalog → inconclusive by
  construction; reported as such.

## H3 — trade war hurts import-dependent sectors

- **Claim:** `trade_exposure: import-dependent` names in the tariff's
  target sector show negative CAR_m5p20 on `trade_tax_wall` events;
  export-dependent names in the *target* country show the mirror.
- **Pilot candidates:** DELTA (TH electronics exports → US tariffs),
  TSLA (CN→US autos).
- **Kill:** tariff events are usually telegraphed months ahead — if
  pre10 already contains the move, the event is re-classified
  `surprise:false` and measured on announcement-date windows only.

## H4 — conflict proximity: defense up, tourism/leisure down

- **Claim:** on `hot_conflict` events, defense-sector names positive
  CAR, tourism/leisure/airline names negative — direction by sector,
  not by country.
- **Pilot candidates:** AOT (tourism channel), defense names TBD in
  Phase 2 matrix expansion.
- **Kill:** sector classification must be pre-registered per name in
  the matrix (`sectors:` field) — post-hoc sector assignment is a
  researcher-degree-of-freedom and invalidates the test.

## H5 — accident is company-specific, sector-positive

- **Claim:** on `accident_disaster`, the affected company drops while
  same-sector peers show non-negative CAR (capacity reallocation —
  same shape as the tech-shock peer finding).
- **Test:** announcer CAR vs peer CAR, paired per event.
- **Kill:** needs >=5 accident events with a clean single-company
  attribution; multi-company disasters (earthquakes) are excluded by
  rubric inclusion rule 2 unless one firm is clearly dominant.

## H6 — Thailand transmission is weak (honest-null candidate)

- **Claim (null-expected):** SET names show smaller |CAR| than matched
  US names on the same global event, consistent with the tech-shock
  precedent.
- **Test:** paired |CAR| SET vs US-exposed names per event; report the
  ratio with CI.
- **Note:** this is the hypothesis most likely to return "no edge" —
  that IS the deliverable if true: it tells us geopolitical signals
  don't belong in the SET strategy book.

## H7 — regulatory shocks re-rate with a lag

- **Claim:** `political_tension`/`sanctions` regulatory events show
  peak |CAR| in m5p20..m5p60, not day0 — the re-rating is digestive.
- **Test:** CAR term-structure per event type; report which window
  carries the signal.
- **Kill:** with telegraphed events the "lag" is just continued
  anticipation drift — distinguish via the pre10 slope.

## Battery-level rules

- Every hypothesis reports: n_events, n_firms, CAR mean/median/CI per
  window, placebo percentile, deflated significance bar.
- Negative/null results are findings — the report has a "what did NOT
  work" section by construction.
- Phase 3 cannot add, drop, or re-word hypotheses after seeing data;
  amendments require a dated addendum here BEFORE the run.
