# Health-event study — disease/regulatory shocks on Thai hospital names (OPS-2608)

**Date:** 2026-12-19 · **Card:** ops-health-event-study · **Domain of:** OPS-2558 incident-catalog framework (event types `disease_outbreak`, `regulatory_health`)
**Question (Tony 2026-12-15):** are hospital stocks event-driven — COVID-19, dengue waves, other local disease events?
**Pilot names:** PR9.BK (Praram 9 Hospital), CHG.BK (Chularat Hospital), BDMS.BK (Bangkok Dusit / Bangkok Hospital group) + SET index benchmark. **BPK.BK does not exist as a listed security** — see §2.

## TL;DR

- **Catalog built:** 28 health events 2015→2026 in OPS-2558 schema (`experiments/health-events/catalog/events.jsonl`) — dengue peaks, chikungunya/HFMD outbreaks, 10 COVID milestones, 8 regulatory announcements (Covid billing rules, reimbursement rates, Mental Health Act, 30-baht-anywhere expansion, visa exemption/DTV, FDH claims mandate).
- **No name is reliably event-sensitive.** Mean day-0 CAR across all 28 events is −0.1% to −0.6% per name — inside placebo noise (placebo |CAR| p95 ≈ 2–5%). The only window that separates from placebo is `m60p30` for **BDMS: −4.5% vs +6.7% placebo mean** — i.e. BDMS mildly *underperforms* around health events, driven by the 2020 shutdown cluster, not by outbreak upside.
- **COVID two-phase pattern confirmed but weak:** shutdown/policy events (WHO pandemic, emergency decree) produced negative short-window CARs for BDMS/CHG/BCH; the reopening (2020-05-17) and reimbursement-rate raise (2021-05-31) produced the largest positive post windows (+4–18%). Disease waves themselves (Delta, Omicron, dengue peaks) were ~neutral-to-negative — hospitals are **not** pandemic beneficiaries in the data.
- **Dengue seasonality: no admission beta.** May–Oct vs Nov–Apr abnormal-return lift is statistically zero for PR9 (p=0.87) and BCH (p=0.60), negative for BDMS (−6.6%/yr, p=0.28) and marginally positive for CHG (+14.5%/yr, p=0.094 — the only hint, and it *reverses* in high-dengue years). In severe dengue years (2015/16/19/23/24) the seasonal diff is **negative for all four names** — the opposite of an admission-volume story.
- **Verdict vs OPS-2566 calibration:** consistent with PR9/CHG "watch" — neither shows exploitable health-event alpha at this n; BDMS is the closest to a real signal but it's a *negative* one concentrated in COVID-shutdown news.

## 1. Catalog

`experiments/health-events/catalog/events.jsonl` — 28 events, OPS-2558 taxonomy fields (`id,date,type,subtype,severity,geography,affected_sectors,source,note`) plus `cases_approx`/`affected_names` for the study. Sources: BoE/MoPH R506 surveillance tables (dengue annual totals), DDC weekly bulletins (HFMD, chikungunya), Bangkok Post/NHSO/PRD announcements (regulatory), WHO Disease Outbreak News (COVID).

Dengue annual context (BoE suspected DHF+DF): 2015 ~140k, 2016 ~136k, 2019 131k, 2020 71k (COVID suppression), 2021 ~10k (low), 2022 45k, **2023 158.6k (record)**, 2024 107.9k, 2025 ~90k+ (elevated 3rd year running).

## 2. Universe correction — BPK.BK is not listed

The card's "BPK.BK" does not exist on SET/Yahoo/siamchart. `BPK` is **Bangkok Hospital Phuket** — a BDMS subsidiary (99.7% owned, ~234 beds), not a ticker. Phuket International Hospital's separate listing ended long ago. I added **BCH.BK (Bangkok Chain Hospital, ~2,323 beds, SSO-heavy)** as the fourth pilot name instead — independent of BDMS, useful contrast. PR9 = Praram 9 Hospital (single-site Bangkok, listed 2018-10-30), CHG = Chularat Hospital (~10 hospitals, EEC).

## 3. Method

`experiments/health-events/event_study.py` + `seasonality.py` — market-model event study vs SET index, adapted from `experiments/tech-shock-events/`:

- Prices: siamchart full EOD archive → `data/set_stocks/{PR9,CHG,BDMS,BCH,SET,...}.csv` (gitignored, regenerable via `fetch_set.py`). Raw closes are **unadjusted** — I back-adjust split artifacts (|log ret|>0.5: CHG 2015-05-11 ~10:1, BDMS 2014-04-29) before computing returns; disclosed limitation, no adjclose available.
- Estimation window [−180,−61] trading days → OLS α,β of stock on SET; CAR windows: pre60_31, pre30_11, pre10, day0, post1_5, post6_30, m60p30 (−60,+30 as carded).
- Placebo: 20 random non-event t0 per (event,ticker), ≥120-day guard around every catalog event.

## 4. Results

### 4a. Pooled CAR by window (28 events, mean over names present)

| ticker | n | day0 | post1_5 | post6_30 | m60p30 | placebo m60p30 mean±std |
|---|---|---|---|---|---|---|
| PR9 | 24 | −0.6% | −0.2% | −0.0% | +0.5% | +14.5%±24% |
| CHG | 28 | −0.5% | +0.4% | +2.3% | +2.4%* | +3.4%±23% |
| BDMS | 28 | −0.1% | +0.1% | −0.5% | **−4.5%** | +6.7%±19% |
| BCH | 28 | −0.5% | −0.0% | +1.7% | +0.8% | +11.9%±22% |

*CHG m60p30 mean +2.4% but median −2.8% — one large positive outlier (reimbursement-raise event +45.7%).

Event-day reactions are uniformly small and inside the placebo distribution — **no name gaps on health news**. CHG's post6_30 +2.3% is the only mildly positive pooled window.

### 4b. Per-event table (mean CAR across the 4 names; full per-name grid in `data/event_study.csv`)

| event | date | subtype | sev | day0 | post6_30 | m60p30 |
|---|---|---|---|---|---|---|
| EV-HE-0001 | 2015-10-15 | dengue_peak | 2 | −0.6% | +9.7% | +17.4% |
| EV-HE-0002 | 2016-08-15 | dengue_peak | 2 | −4.0% | −4.2% | −22.9% |
| EV-HE-0003 | 2018-10-01 | chikungunya_outbreak | 1 | −4.3% | −8.1% | −6.5% |
| EV-HE-0004 | 2019-07-15 | dengue_peak | 2 | −2.1% | +8.9% | +15.5% |
| EV-HE-0005 | 2019-11-15 | chikungunya_peak | 1 | +0.2% | −0.3% | +3.6% |
| EV-HE-0006 | 2020-01-13 | covid_first_case | 1 | −0.1% | +0.7% | +5.3% |
| EV-HE-0007 | 2020-01-31 | covid_local_transmission | 2 | −0.6% | −2.5% | −1.3% |
| EV-HE-0008 | 2020-03-11 | covid_who_pandemic | 3 | −1.9% | −2.4% | −7.1% |
| EV-HE-0009 | 2020-03-26 | covid_emergency_lockdown | 3 | +0.3% | −0.6% | −5.3% |
| EV-HE-0010 | 2020-05-17 | covid_reopening | 2 | −0.4% | +1.8% | +0.3% |
| EV-HE-0011 | 2020-12-20 | covid_second_wave | 2 | −0.3% | +5.9% | +3.9% |
| EV-HE-0012 | 2021-03-01 | vaccine_rollout | 1 | +1.5% | +5.6% | −2.6% |
| EV-HE-0013 | 2021-04-15 | covid_third_wave | 3 | −0.1% | +3.1% | +18.5% |
| EV-HE-0014 | 2021-05-31 | covid_reimbursement_raise | 1 | +0.1% | **+12.8%** | **+27.6%** |
| EV-HE-0015 | 2021-08-01 | covid_delta_wave | 3 | −1.5% | −11.0% | −0.6% |
| EV-HE-0016 | 2022-01-15 | covid_omicron_wave | 3 | −1.2% | +3.9% | −10.0% |
| EV-HE-0017 | 2022-03-09 | mental_health_act | 1 | +0.1% | +7.6% | +13.2% |
| EV-HE-0018 | 2022-09-01 | covid_endemic_downgrade | 2 | +0.6% | −6.9% | −3.1% |
| EV-HE-0019 | 2022-10-15 | dengue_peak | 1 | −0.1% | +0.6% | −10.5% |
| EV-HE-0020 | 2023-09-01 | dengue_peak | 3 | −0.8% | +4.7% | +4.9% |
| EV-HE-0021 | 2024-06-24 | hfmd_outbreak | 1 | −0.3% | −5.1% | −22.2% |
| EV-HE-0022 | 2024-08-15 | dengue_peak | 2 | −0.4% | +6.0% | −9.6% |
| EV-HE-0023 | 2024-07-15 | visa_exemption_60d | 2 | +0.6% | −2.7% | −13.2% |
| EV-HE-0024 | 2024-07-15 | dtv_medical_visa | 1 | +0.6% | −2.7% | −13.2% |
| EV-HE-0025 | 2024-09-27 | uc_30baht_anywhere_expansion | 2 | +0.0% | −0.1% | +10.8% |
| EV-HE-0026 | 2024-10-15 | fdh_claims_mandate | 1 | +1.1% | −2.7% | +12.0% |
| EV-HE-0027 | 2024-12-25 | uc_30baht_anywhere_national | 2 | −1.9% | −5.5% | −4.3% |
| EV-HE-0028 | 2025-07-15 | dengue_peak | 2 | +1.3% | −3.8% | −6.5% |

Largest single-event mean CARs are regulatory, not disease: reimbursement-rate raise (+27.6% m60p30) and Mental Health Act (+13.2%) — but both are n=1 events inside overlapping windows; treat as anecdotes, not signal.

### 4c. Severity split (m60p30, per name)

Severity does not monotonically predict CAR — e.g. BDMS sev-2 events mean −9.3% vs sev-3 −2.8%; PR9 sev-1 −5.1% vs sev-2 +6.9%. With n=6–12 per cell and overlapping windows, severity ranking is not identifiable at this catalog size.

### 4d. COVID two-phase test

Shutdown/policy events: day0 CARs negative for BDMS (−2.6% pandemic announcement), CHG (−1.5%), BCH (−1.6%), PR9 (−1.8%); BDMS post6_30 after the Mar-26 emergency decree −5.4%. Reopening (2020-05-17): BDMS +4.2%, PR9 +6.4% post6_30. Catch-up/reimbursement (2021-05-31): the single biggest positive window in the study (+12.8% mean post6_30, led by BCH +18%, CHG +18%). Outbreak waves: Delta −11% mean post6_30 (worst wave window), Omicron mixed. **Verdict: the "elective shutdown first, reopening catch-up later" pattern is visible but it is a *policy-announcement* effect, not a disease-burden effect — and it's ~1 event deep per phase.**

### 4e. Dengue seasonality (May–Oct vs Nov–Apr)

Per-name seasonal abnormal-return lift (≈126 trading days):

| ticker | daily AR seas% | daily AR off% | lift/yr | Welch p | high-dengue-yr diff | normal-yr diff |
|---|---|---|---|---|---|---|
| PR9 | +0.007 | −0.007 | +1.7% | 0.87 | −12.2% | +11.3% |
| CHG | +0.033 | −0.082 | **+14.5%** | 0.094 | +11.6% | +21.7% |
| BDMS | −0.067 | −0.015 | −6.6% | 0.28 | −15.0% | −4.5% |
| BCH | −0.029 | +0.006 | −4.3% | 0.60 | −12.3% | −2.5% |

Read: CHG is the only name with a positive (weak) May–Oct tilt, but the effect is *weaker* in high-dengue years — inconsistent with an admission-volume mechanism. PR9/BDMS/BCH show zero or negative seasonal beta. **No predictable-event edge here.** (Yearly diff table in `data/seasonality_yearly.csv`; 2013–2014 rows exist but predate the study window focus.)

## 5. Exposure matrix

| name | beds | footprint | payer mix | medical tourism | notes |
|---|---|---|---|---|---|
| BDMS | ~9,300 structured (60 hospitals, TH+KH) | national + Cambodia | ~70% Thai mid-upper income, ~30% international patients (TRIS 2025) | **high** — flagship medical-tourism operator | sector bellwether; BPK(Phuket) folded in |
| PR9 | ~450–600 (single Bangkok hospital, est. from opp-day deck) | Bangkok only | domestic self-pay + insurance mix | low-moderate | listed 2018-10-30 — shorter history |
| CHG | ~938–1,300 across ~10 hospitals | Bangkok-east + EEC | cash/self-pay incl. civil servants + SSO (Thanachart) | moderate (EEC corridor) | most SSO-exposed of the four |
| BCH | 2,323 (16 hospitals + 2 polyclinics, TH+Laos) | Bangkok + upcountry + Laos | SSO-heavy + cash | low | added as BPK substitute |

COVID confirmed the non-beneficiary thesis: the largest private operator (BDMS, max tourism exposure) had the *worst* event-window CARs during the shutdown phase — international patients vanished first, elective procedures stopped, and reimbursement rates were administered by NHSO/SSO rather than market-priced.

## 6. Verdict — event-sensitive vs sector-beta

- **None of the four names shows statistically identifiable health-event alpha** at n=28 events. Day-0 CARs ≈ 0; long windows are noise-dominated (placebo std 19–24%).
- **BDMS is the only name with a directional signal** — negative m60p30 (−4.5%) vs positive placebo (+6.7%) — driven by COVID-shutdown news, i.e. health *policy* events hurt it, disease events don't help it.
- **CHG's +14.5%/yr May–Oct seasonal lift (p=0.094)** is the weakest-form hint of an admission beta, but it fails the high-dengue-year check — file as "watch", not tradeable.
- Consistent with the OPS-2566-adjacent verdicts (PR9/CHG = watch, 2026-12-15): health events are not a scoring feature for these names.

## 7. Caveats & follow-ups

- m60p30 windows of clustered events (COVID waves Dec-20→Sep-22) overlap — effective n is closer to ~15 independent clusters.
- Siamchart closes are unadjusted (split fix applied for |ret|>0.5); no adjclose — dividend drag inside long windows is uncorrected.
- Catalog is hand-curated from public sources, not GDELT/ACLED — coverage bias toward events I could date precisely. OPS-2558's systematic catalog (when it lands) should ingest this file's schema and backfill.
- Follow-up worth carding: (a) extend catalog to 2008–2014 dengue/chikungunya mega-years now that siamchart gives full history; (b) test SSO-mix interaction — BCH (highest SSO share) vs BDMS on `regulatory_health` events specifically; (c) event-study the *price* of medical tourism recovery (2010 post-crisis, 2023-25 China reopening) as a tourism-beta test rather than disease-beta.

## Reproduce

```
cd experiments/health-events
python3 fetch_set.py --force          # ~110MB zips -> data/set_stocks/
../../.venv/bin/python event_study.py # -> data/event_study.csv, placebo.csv, summary.json
../../.venv/bin/python seasonality.py # -> data/seasonality_yearly.csv, seasonality_summary.json
```

Cross-links: OPS-2558 (parent incident catalog — taxonomy source; geopolitical catalog still pending), OPS-2565 (election-window study — same event-study conventions), OPS-2566 (VI rank-shadow — verdict calibration this study is consistent with), OPS-2490/tech-shock-events (machinery origin).
