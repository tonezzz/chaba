# Catalog source review — quarterly cadence (Phase 2, card geopolitical-risk-phase2-catalog-build)

`events.jsonl` is append-mostly: new events are appended with the next free
`GEO-NNNN` id; existing records are only edited to fix factual errors or
re-tag confound flags (never silently — edits get a `note:` amendment).

## Source hierarchy (per RUBRIC-GEO.md) and how it was used for v1

1. **GDELT** — intended primary discovery layer. The v1 catalog (138 events,
   2015-01 → 2026-12) was built by expert curation of canonical, dated,
   source-verifiable events rather than bulk GDELT artlist pulls; GDELT is
   reserved for the quarterly top-up pass to catch events the curated list
   missed (tone < -5, geo/theme filters).
2. **ACLED** — ground truth for `hot_conflict`/`political_tension`
   (battles, explosions, protests). Not bulk-pulled for v1; quarterly
   review should diff ACLED country-week spikes against catalog coverage.
3. **OFAC SDN / BIS Entity List diffs** — `sanctions_export_controls`.
   v1 records designation *events* (JCPOA exit, Russia packages, BIS chip
   rules, Huawei Ascend, Iran blockade) rather than every quarterly list
   diff; the quarterly review should diff the lists and append one event
   per material addition batch, per the rubric.
4. **Government notices** — `trade_tax_wall` (US Federal Register, Thai
   Royal Gazette, EU Official Journal). v1 covers the major rounds
   (232/301 series, CBAM, Section 122/IEEPA litigation, EV/EU duties,
   port fees, mineral tariffs, TH BOI EV incentives pending next pass).
5. **Wires** — `accident_disaster`/`sovereign_stress` where GDELT recall
   is thin.

## Quarterly review checklist (run ~Jan/Apr/Jul/Oct)

- [ ] GDELT artlist query per type for the trailing quarter; candidate
      events not already in `events.jsonl` → append or reject with reason.
- [ ] OFAC SDN + BIS Entity List diff since last review → one
      `sanctions_export_controls` event per material batch.
- [ ] Federal Register / Royal Gazette / EU Official Journal tariff &
      excise notices → `trade_tax_wall`.
- [ ] ACLED country-week spike check for `hot_conflict`/
      `political_tension` coverage gaps.
- [ ] Wire sweep for `accident_disaster`/`sovereign_stress` (disasters,
      defaults, IMF programs, FX regime breaks).
- [ ] Confound pass: events within 5 trading days of a larger same-type
      event get `note: "clustered-with GEO-NNNN"`; overlapping
      different-type clusters flagged, never merged.
- [ ] Severity sanity: severity>=2 rows carry a one-line justification
      in `note` (rubric rule).
- [ ] `source_url` liveness spot-check (sample ~10% of new + all
      non-Wikipedia URLs).

## Known v1 limitations (honest)

- Curated, not exhaustive — small-n per type is expected (rubric
  limitation note); the quarterly GDELT pass is the recall safety net.
- `accident_disaster` n=15 is the thinnest type vs the >=5-event H5 kill
  threshold — the quarterly wire sweep should prioritize it.
- `sovereign_stress` n=12 — same watch.
- 2026 events are sourced from wire/analysis URLs (Guardian timeline,
  padhaku, CFR, Reuters, Fitch) rather than Wikipedia where the events
  are still unfolding; re-point to canonical articles once stable.
- Wikipedia `source_url`s are catalog-level pointers; Phase 3 may want to
  upgrade load-bearing events (severity 3) to wire/official URLs.
