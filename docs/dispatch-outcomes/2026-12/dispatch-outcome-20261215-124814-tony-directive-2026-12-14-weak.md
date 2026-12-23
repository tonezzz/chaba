# Dispatch outcome — verdict-triage-ranking-order-assessment-15a1c7

## What changed

- `scripts/vi-verdict-triage.py` (new, executable) — ranks every pending
  assessment draft in `docs/reports/assessments/` by human-verdict
  information value. Pending = empty `verdict:` front-matter (same
  signal `vi-verdict-report.py` uses). Features per card spec:
  - hypothesis test: inverted sector (reads newest
    `docs/reports/vi-sector-decay-*.json` spearman<0 set; **.BK only**,
    matching vi-assess.py — US names don't inherit TH-universe
    inversion), chain-link via `corporate-group-map-2026-12-15.csv`
    membership or linkage/FIDi/bank-credit thesis keywords, gate class
    (gate-passer / near-miss / score-outlier)
  - score extremeness: |score − 60.7 universe median| (209-name union
    of both phase-0 scorecards, run-2 preferred)
  - sector diversity: sector not in the verdicted set
    (Basic Materials, Comm Services, Energy, Financial Services,
    Industrials, Real Estate)
  - US-name rarity: non-.BK syms get +3 (first US verdicts set the
    calibration baseline)
  - recency: ≤1pt decaying over 30 days
  Every component is emitted per name in the JSON — the ranking is
  fully auditable. Modes: default top-10 table, `--json`, `--next`
  (single recommendation), `--top N`, `--write` (dated report pair).
- `docs/reports/verdict-triage-2026-12-15.{md,json}` — first ranked
  list: 41 pending / 8 verdicted. Top-10: HMPRO.BK, MINT.BK, INTU,
  CRM, GPSC.BK, CRC.BK, ACN, COM7.BK, QCOM, BCPG.BK.
- `docs/ssot/jobs/trading/2026-12-15-verdict-triage-ranking.yml` —
  runbook/refresh trail (re-run `--write` weekly or on new drafts;
  no systemd job — point-in-time report, deterministic script).

## Result

Committed `c86dcb27502` on `dispatch/20261215-124814-...-weak`
(4 files, +1488). Prior 4 dispatch failures were provider rate-limit
exit=1s, not code — no fix needed, this attempt ran clean. SSOT
pre-commit validation passed.

## How to verify

- `python3 scripts/vi-verdict-triage.py --next` → prints `HMPRO.BK`
- `python3 scripts/vi-verdict-triage.py` → top-10 table
- `git show c86dcb27502 --stat`

## Notes / judgment calls

- "Wired into verdict-pick flow" = the `--next` helper + committed
  report; there is no automated verdict-picker to hook (verdicts are
  human). Refresh is manual/weekly via `--write` — documented in the
  jobs yml.
- Sparse 2026-12-15 drafts (APT/OR, no scorecard row) still rank on
  non-score features; `score_dist` is null in JSON.
- Sector-decay inversion deliberately restricted to .BK names —
  vi-assess.py treats it as TH-universe-only; US Communication
  Services names (T) do not get the inverted bonus.

lessons:
- Sector-decay "inverted sector" is TH-universe only — vi-assess.py gates it on `.BK` suffix; copying the sector list to US names over-claims.
- Verdict state lives in assessment front-matter `verdict:` — check it before parsing `- Decision:` checkboxes.
- corporate-group-map-2026-12-15.csv corrects loose "PTT ecosystem" assumptions: OR.BK is PTT group, BCPG is Bangchak, APT is property_dev.
