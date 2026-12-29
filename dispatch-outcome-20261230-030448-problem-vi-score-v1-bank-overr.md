# Dispatch outcome — vi-bank-scorecard (attempt 1, con01)

## What changed

- **`scripts/vi-bank-fundamentals.py` (new)** — read-only data layer for
  the 9 listed SET banks (`TH_BANK_TICKERS` from `set_pit_sectors.csv`
  sector=BANK/Listed). Parses the `set50_factsheets/api/<T>/` harvest
  (bank form: BS 104/109/110/111/123, IS 125–139, plus `factsheet_ratio`
  ROE/ROA/NIM/net-margin and `factsheet_growth` loan/deposit/NP YoY) and
  the committed `docs/reports/bank-mda-panel-*.csv` (real NPL + coverage
  for BBL/KBANK). Api dir resolves via `VI_FACTSHEET_API_DIR` →
  repo-relative exec-checkout path → `$DATA_DIR`. `bank_metrics()` is
  lru_cached, returns `None` for non-banks/missing sources.
- **`scripts/vi-score.py`** — `scorer="bank"` added to `--scorer`
  choices; `compute_metrics` attaches `m["bank"]` only for that scorer;
  `score()` early-returns `_bank_score()` for names carrying bank data
  (weights: capital adequacy 20, asset quality 20, profitability 20,
  growth 15, owner alignment 10, valuation 15 — missing inputs →
  neutral 0.3 per v1 convention); `intrinsic_value()` uses earnings IV
  only (Yahoo FCF is meaningless for lenders). **The v1 path is
  byte-for-byte untouched** — every addition is guarded by
  `scorer == "bank"`.
- **`scripts/vi-paper.py`** — `SHADOW_VARIANTS += {"id": "bank",
  "scorer": "bank", "sector_cap": None}`. Scorer-string variant:
  `extra_scorers`, `variant_view` (`alt['bank']`), `period['shadow']`
  echo and `live_select` routing all pick it up automatically; no
  sector fetch needed (no cap/exclude/projection/top_n/min_hold_q).
- **`docs/ssot/jobs/trading/2026-12-30-vi-bank-scorecard.yml`** — trail.

## Design notes / proxies (honest gaps vs card wording)

- **CET1** is Pillar-3 disclosure, not in the SET factsheet API →
  proxy = `equity_parent/total_assets` (latest BS), full marks at 15%.
- **NPL/coverage** exist only for BBL+KBANK (MD&A panel) → other banks
  use the credit-cost proxy `-ECL reversal / avg loans` (latest FY),
  blended 60/40 with reported NPL+coverage where both exist.
- Non-bank names and banks without reachable fundamentals **fall back
  to v1 legs** → the shadow book stays a full-universe ranking.
- On hosts without the factsheet api dir the variant silently scores
  everything v1 — documented degradation. The api store lives on the
  tony-dell exec checkout (`~/CascadeProjects/chaba/experiments/
  gold-thb-usd-causality/data/set50_factsheets/api`, ~1.1G, NOT in the
  shared data tier) — which is where vi-paper refresh runs.

## Verified (con01 worktree, real data)

Pulled the 9 bank api dirs + 8 bank fundamentals caches read-only from
tony-dell into gitignored worktree paths, then:

- `bank_metrics()` resolves all 9 banks; `AAPL`/non-banks → `None`.
- `score(m,'TH','bank')` vs v1 on identical recs — **distinct bank
  scores**: BBL 70.0 (v1 61.3), KBANK 76.2 (59.6), SCB 76.1 (56.7),
  KTB 71.7 (59.7), TCAP 74.8 (59.5), TISCO 71.7 (61.2), KKP 68.9 (58.8),
  TTB 68.3 (61.9). PTT.BK non-bank → identical 72.7 (hybrid fallback).
- `shadow_select` on the variant: only 1 name passes the strict gate
  (score≥60 AND px≤0.77·IV — banks trade near earnings-IV so MOS is
  tight), rule widens to top-quintile → picks KBANK/SCB/TCAP — **bank
  picks land in the shadow book**.
- v1 scores on the same recs match the ledger exactly (BBL 61.3,
  TTB 61.9, …) → **live selection untouched**.
- Edge cases: empty/sparse `m['bank']` → neutral 0.3s or v1 fallback;
  `py_compile` clean on all three files; `--scorer bank` accepted.

## How to verify post-merge

- `python3 scripts/vi-score.py --scorer bank --no-bars --thai 5` on the
  exec checkout → bank rows carry `components` with the six bank keys.
- Next `vi-paper.py refresh` on tony-dell: `periods[-1].shadow.bank`
  appears with `names` (expect bank-heavy picks) and `rule`/`notes`.
- `ledger['live_selector']` stays `None`/v1; live `selected` unchanged.

## Spec coverage

```yaml
spec_coverage:
  - item: "add a bank-specific shadow scorer variant (scorer='bank' in vi-score.py + SHADOW_VARIANTS entry in vi-paper.py)"
    status: done
    note: "scorer='bank' implemented + {id:bank, scorer:bank} registered; extra_scorers plumbing automatic"
  - item: "using bank pillars: capital adequacy (CET1), asset quality (NPL/coverage), profitability (NIM, ROE), growth (loan growth YoY)"
    status: done
    note: "all four pillars implemented; CET1->equity/assets proxy and NPL/coverage->credit-cost fallback documented (Pillar-3 CET1 not in SET factsheet API)"
  - item: "source TH bank fundamentals from SET factsheets / bank statements"
    status: done
    note: "set50_factsheets api harvest (bank form accounts + ratio/growth endpoints) + committed bank-mda-panel CSV"
  - item: "acceptance: bank scorer variant in SHADOW_VARIANTS"
    status: done
    note: "scripts/vi-paper.py SHADOW_VARIANTS entry added"
  - item: "acceptance: scores BBL/SCB/KTB/... distinctly"
    status: done
    note: "verified on real caches: 68.3-76.2 spread vs v1's flat 56.7-61.9"
  - item: "acceptance: next refresh shows bank picks in its shadow book"
    status: partial
    note: "variant auto-seeds next refresh (update_shadow setdefault); shadow_select simulation picks banks — real refresh runs post-merge on tony-dell"
  - item: "acceptance: live selection untouched"
    status: done
    note: "v1 scores byte-identical on same recs; live_select v1 fast-path unaffected; all changes guarded by scorer=='bank'"
```

## Lessons

- `compute_metrics(rec, scorer)` is called once per extra scorer per
  symbol in `fetch_scores` — a scorer-string variant needs ZERO
  vi-paper.py plumbing beyond the SHADOW_VARIANTS entry when it has no
  sector/projection fields; `variant_view` reads `row['alt'][scorer]`
  automatically.
- SET factsheet `factsheet_ratio`/`factsheet_growth` `data[]` rows key
  metrics by Thai `accountName` substrings and return PERCENT units —
  match on 'ผู้ถือหุ้น'/'จากสินทรัพย์'/'ดอกเบี้ยสุทธิ' (careful:
  'ผู้ถือหุ้น' and 'จากสินทรัพย์' share the 'อัตราผลตอบแทน' prefix —
  truncated keys collide) and divide by 100.
- IS acct 137 (ECL) is a REVERSAL line: positive = net reversal →
  credit cost = -ecl/avg_loans (negative = good).
- The set50_factsheets api store (~1.1G) is NOT in the shared data
  tier — it only exists on the tony-dell exec checkout; code that
  needs it must degrade gracefully off-dell (this variant falls back
  to v1 legs).
- Bank "FCF" from Yahoo is not meaningful — earnings-yield IV is the
  right bank valuation leg (dropped iv_fcf for bank-scored names).
