# dispatch outcome — vi-moat-proxy-replace (OPS-3301, attempt on con01)

## What changed / was found

**v2 moat proxies verified live, FCF cross-ref resolved (answer: NOT
fed by derived FCF), and the scorer-v2 shadow now reports moat
sub-score inputs every refresh.** Prior dispatch failures on
tony-omen/tony-dell were infra (exit=1 in ~14s wall — devin CLI died
at startup, no work attempted); this run did the work.

- `scripts/vi-paper.py` (additive, mark-only — live v1 selection
  untouched):
  - `MOAT_INPUT_KEYS` + `_moat_inputs()`; `fetch_scores` stores
    `comps` + `moat_inputs` under `row['alt'][scorer]` for every
    shadow scorer and `row['moat_inputs']` on the live v1 row.
  - `variant_view` passes `comps`/`moat_inputs` through.
  - `_shadow_moat()` — v2-scorer-only report block:
    `coverage` = per-input present/total across the universe,
    `picks` = per-selected-name {sym, moat_proxies, revenue,
    capex_rev, rd_rev, has_rd, op/gp margin CVs}. Written to
    `period['shadow'][id]['moat']` in the ledger and printed as a
    "moat inputs (v2)" line in the .md narrative.
- `tests/test_vi_score_v2_moat.py` (new): v1 moat flat 0.325 on both
  synthetic names; v2 discriminates (0.940 vs 0.296); margin-CV leg
  independently moves moat.
- `tests/test_vi_paper_moat_report.py` (new): non-v2 -> None;
  coverage+picks shape; variant_view pass-through.
- `docs/reports/vi-moat-proxies-2026-12-30.md` (new): proxy spec
  table, v1 flat post-mortem, live smoke table, FCF lineage,
  coverage caveat + fallback trigger, promotion status, verify cmds.
- `docs/ssot/jobs/trading/2026-12-30-vi-moat-proxy-shadow-report.yml`
  (new): trail.

## Key findings

- **v1 flat root cause** (documented): v1 never resolves revenue
  (gutted incomeStatementHistory; annualOperatingRevenue is v2-only)
  -> moat_s = 0.45*0.3+0.30*0.3+0.25*0.4 = 0.325 for every name.
- **v2 moat discriminates**: synthetic 0.940 vs 0.296; live smoke
  `vi-score.py --thai 5 --us 0 --scorer v2` on real Yahoo data —
  DELTA 0.659, PTT 0.661, KBANK 0.480, GULF 0.410, KTB 0.465.
  capex_rev + revenue populated 5/5 .BK names.
- **FCF lineage**: `set_fcf` (vi-thai-cashflow-fix) has ZERO
  consumers — grep-verified. v2 moat is fed by Yahoo timeseries
  (annualCapitalExpenditure / annualResearchAndDevelopment /
  annualOperatingRevenue / margin series), same source as the v2
  backtest evidence. FCF-fed legs (fcf_s, fcf_yield, iv_fcf) read
  annualFreeCashFlow timeseries, also not set_fcf.
- **Residual TH flat spots**: rd_rev None for 4/5 smoke names
  (Thai filers rarely report R&D -> rd_term at 0.2 default; leg
  discriminates mainly US names); margin CVs unserved for banks
  (bank scorer is the bank-native answer). moat.coverage quantifies
  both universe-wide at next refresh.
- **Promotion bar NOT fired**: scorer-v2 shadow seeded 2026-12-15 has
  0 tracked refreshes (PROMO_MIN_REFRESHES=4; next refresh ~
  2027-02-15). No promotion decision card created — per spec.

## Follow-up filed

- `vi-set-fcf-scorer-consumer` (OPS-3765, backlog, spec_verified
  stamped): set_fcf has no consumer — decide v2-only fallback
  (disclosed_pre_fin_cf/disclosed_icf), PIT-lane-only, or retire.

## How to verify

```
python3 -m pytest tests/test_vi_score_v2_moat.py \
    tests/test_vi_paper_moat_report.py tests/test_vi_paper_*.py -q   # 49 pass
git show --stat HEAD                                                # 5 files
python3 scripts/vi-score.py --thai 5 --us 0 --scorer v2 --no-bars \
    --json /tmp/v2.json --md /tmp/v2.md   # live moat 0.41-0.66 on .BK
# after next vi-paper refresh:
jq '.periods[-1].shadow["scorer-v2"].moat' docs/reports/vi-paper-ledger.json
```

spec_coverage:
  - item: "push the v2 moat proxies (capex/revenue, R&D/revenue, margin CV)"
    status: done
    note: "proxies already coded under --scorer v2; verified discriminating offline + live smoke; pushed into shadow reporting"
  - item: "confirm the v2 moat sub-score is fed by derived FCF (card vi-thai-cashflow-fix)"
    status: done
    note: "confirmed NEGATIVE — set_fcf has zero consumers; moat fed by Yahoo timeseries; documented + follow-up card OPS-3765"
  - item: "document the proxies"
    status: done
    note: "docs/reports/vi-moat-proxies-2026-12-30.md + jobs SSOT yml"
  - item: "promotion only if the pre-registered shadow bar fires (3-4 quarters)"
    status: done
    note: "bar at 0/4 tracked refreshes — no promotion; nothing to promote yet"
  - item: "acceptance: scorer v2 shadow keeps reporting moat sub-score inputs"
    status: done
    note: "period['shadow'][id]['moat'] = coverage + per-pick inputs, .md narrative line; tests cover it"
  - item: "acceptance: promotion decision card created iff the bar fires"
    status: done
    note: "bar has not fired -> correctly no card created"
  - item: "constraints: advisory only — MUST NOT touch live vi-score.py v1 moat. Shadow/v2 only."
    status: done
    note: "vi-score.py untouched; vi-paper.py changes additive shadow-reporting only; live selection path unmodified"

lessons:
  - "vi-paper shadow obs record NAV/names only — component detail must be plumbed fetch_scores -> variant_view -> shadow_out explicitly; alt[sc] silently dropped comps before this card."
  - "set_fcf (vi-thai-cashflow-fix) is write-only cache enrichment — verify consumers with grep before assuming a derived field feeds a scorer."
  - "Yahoo timeseries serves annualCapitalExpenditure+annualOperatingRevenue for top-turnover .BK names (5/5 smoke) but NOT R&D for most Thai filers and NOT margin series for banks — moat legs need per-input coverage reporting, not just a non-flat check."
  - "vi-score.py --scorer v2 writes reports/vi-score-<date>.{json,md} with NO scorer suffix — never run it with default output paths or it collides with the live v1 report filename; always pass --json/--md."
