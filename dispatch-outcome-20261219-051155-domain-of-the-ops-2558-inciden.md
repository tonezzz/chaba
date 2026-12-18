# Dispatch outcome — ops-health-event-study (OPS-2608)

**Result: DONE.** Built the health-domain event catalog + pilot event study and wrote the deliverable report.

## What changed (commit 59a740430a9 on dispatch branch)

- `experiments/health-events/catalog/events.jsonl` — 28 health events 2015–2026 in OPS-2558 schema (`type` ∈ {disease_outbreak, regulatory_health}, severity 1–3, geography, sources): dengue peaks (2015/16/19/22/23/24/25), chikungunya 2018–19, HFMD 2024, 10 COVID milestones (first case → endemic downgrade), 8 regulatory events (Covid billing ban, reimbursement raise, Mental Health Act, 30-baht-anywhere pilot/expansion/national, 60-day visa exemption, DTV, FDH claims mandate).
- `experiments/health-events/fetch_set.py` — siamchart EOD harvester for PR9/CHG/BDMS/BCH + SET/SET50/SET100/SETHD/MAI (stdlib; data/ gitignored, regenerable).
- `experiments/health-events/event_study.py` — market-model CAR engine (est [−180,−61] vs SET, windows pre60_31…m60p30, 20-draw non-event placebo per event×ticker).
- `experiments/health-events/seasonality.py` — May–Oct vs Nov–Apr abnormal-return test with high-dengue-year split.
- `docs/reports/ops-health-event-study-2026-12-19.md` — deliverable: pooled CAR tables, per-event table, severity split, COVID two-phase analysis, exposure matrix, verdicts.

## Key findings

- **BPK.BK does not exist** — `BPK` is Bangkok Hospital Phuket, a 99.7% BDMS subsidiary, not a listed ticker. Substituted BCH.BK (Bangkok Chain Hospital) as 4th name; documented in report §2.
- No name is reliably event-sensitive: day-0 CARs −0.1% to −0.6%, inside placebo noise. Only BDMS's m60p30 (−4.5% vs +6.7% placebo) separates — a *negative* signal driven by COVID-shutdown policy news.
- COVID two-phase (shutdown negative → reopening/reimbursement positive) is visible but ~1 event deep per phase; disease waves themselves ~neutral-to-negative → hospitals are NOT pandemic beneficiaries in the data.
- Dengue seasonality: no admission beta — CHG +14.5%/yr May–Oct lift (p=0.094, weakest hint) but it *weakens* in high-dengue years; BDMS/BCH negative; PR9 zero. Consistent with OPS-2566-adjacent "watch" verdicts on PR9/CHG.

## How to verify

```
cd experiments/health-events && python3 fetch_set.py --force   # ~110MB
../../.venv/bin/python event_study.py && ../../.venv/bin/python seasonality.py
```
Outputs land in gitignored `data/`; committed artifacts are catalog + scripts + report.

## Caveats

- m60p30 windows of clustered COVID events overlap (effective n < 28).
- Siamchart closes unadjusted for dividends; split artifacts (>50% log moves) back-adjusted — CHG 2015-05-11, BDMS 2014-04-29.
- Catalog is hand-curated (not GDELT/ACLED); OPS-2558 systematic catalog can ingest the schema later.

lessons:
- "BPK.BK" in card specs can be a hospital *code*, not a ticker — Bangkok Hospital Phuket is a BDMS subsidiary; verify tickers against siamchart/Yahoo before fetching (0 rows = not listed, not a fetch bug).
- siamchart EOD closes are unadjusted: |log ret|>0.5 days are share splits/par changes (CHG 2015 ~10:1, BDMS 2014) — back-adjust before any CAR/beta work or seasonal stats explode.
- Thai hospital event sensitivity is essentially nil at monthly-window scale; regulatory *policy* announcements (reimbursement rates, 30-baht-anywhere) move prices more than disease outbreaks — catalog disease vs regulatory separately.
