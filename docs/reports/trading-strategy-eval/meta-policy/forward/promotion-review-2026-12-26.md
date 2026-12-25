# meta-policy PHASE-4 promotion review
generated 2026-12-25T21:22:27+00:00 · bench=always-sector-mom12 (0 marks) · write=True

- **meta-regime-map-v1** — registry=candidate marks=None days=0 excess_vs_bench=+0.00pp verdict=— advance=None
  - skipped: frozen regime classifier — produces labels, not positions; registered as a bet per spec but has no book to shadow
- **meta-regime-gate-flat** — registry=dead marks=None days=0 excess_vs_bench=+0.00pp verdict=— advance=None
  - skipped: terminal registry status dead — stage-6 verdict already applied
- **meta-regime-gate-gold** — registry=dead marks=None days=0 excess_vs_bench=+0.00pp verdict=— advance=None
  - skipped: terminal registry status dead — stage-6 verdict already applied
- **meta-dual-momentum** — registry=incubate-paper marks=no-book days=0 excess_vs_bench=+0.00pp verdict=marginal advance=False
  - gate: verdict_in_allow: verdict='marginal' not in ['pass']; metric:paper_excess_vs_bench: missing or null; min_paper_days: paper_oos_days=0 < 63
- **meta-vol-target** — registry=incubate-paper marks=deferred days=0 excess_vs_bench=+0.00pp verdict=marginal advance=False
  - gate: verdict_in_allow: verdict='marginal' not in ['pass']; metric:paper_excess_vs_bench: missing or null; min_paper_days: paper_oos_days=0 < 63
- **meta-dd-breaker** — registry=dead marks=None days=0 excess_vs_bench=+0.00pp verdict=— advance=None
  - skipped: terminal registry status dead — stage-6 verdict already applied
- **meta-cadence-dual-mom** — registry=incubate-paper marks=deferred days=0 excess_vs_bench=+0.00pp verdict=marginal advance=False
  - gate: verdict_in_allow: verdict='marginal' not in ['pass']; metric:paper_excess_vs_bench: missing or null; min_paper_days: paper_oos_days=0 < 63
