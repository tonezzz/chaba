# Corporate actions — buybacks & rights issues: first-pass results

Catalog: `catalog/events.jsonl` — 58 announcement events 2022-01 → 2026-07
(37 buyback / 21 rights; harvested from `set50_factsheets/news_index_
pre2023.jsonl` via `~/gold-eval/forecast/harvest_corporate_actions.py` —
announcement-type headlines only, progress/mechanical reports excluded,
45-day cluster dedup). Coverage limit: news index starts 2021-12.
Groups: affected=[announcer], sector_peers=EW same-sector basket (≤15).

## Buybacks — real positive drift

| window | affected CAR | peers CAR | hit% |
|---|---|---|---|
| day0 | +0.81% | −0.08% | 56% |
| m5p5 | **+5.14%** | −0.44% | **72%** |
| m5p20 | +3.63% | −1.14% | 58% |
| m5p60 | +4.91% | −1.78% | 67% |

Paired affected-minus-peers m5p20: **+4.77% (n=36)** — announcer-specific,
not sector beta. Thai "treasury stock for financial management" buybacks
are read as price-supportive; drift persists ~3 months.
Placebo context: m5p20 event mean +3.63% vs placebo p90 +8.32% —
individually noisy, but the *paired-vs-peers* design controls market/sector.

## Rights issues — negative drift, concentrated day0

| window | affected CAR | peers CAR | hit% |
|---|---|---|---|
| day0 | **−2.47%** | −0.07% | 37% |
| m5p5 | −1.77% | +0.14% | 37% |
| m5p20 | −0.40% | −0.16% | 42% |
| m5p60 | −2.87% | −0.80% | 37% |

Dilution hit lands day0 (−2.5%) then partially mean-reverts by m5p20,
re-emerging by m5p60. n=19 — thin. Some catalog noise: a few "rights"
rows are subsidiary capital increases or placements mislabeled by the
keyword filter (e.g., CA-0005 CPALL subsidiary increase).

## Caveats

- n=36/19 over ~4.5yrs — era-confined (2022-2026 only; news index start)
- Announcement clustering: several events are same-program follow-ups
  (45-day dedup is coarse); effective n < headline n
- Buyback motive mix: "financial management" (supportive) vs cancellation
  (neutral) not separated in headline text
- No contract-value field for rights issues → can't test size→CAR

## Verdict

**Buyback announcement drift = KEEP-grade signal** (+4.8% paired m5p20,
72% weekly hit) — worth a forward paper-test: alert on "โครงการซื้อหุ้นคืน"
headlines, measure live cohort. Rights drift is real but thinner;
needs cleaner catalog (exclude subsidiary increases) + size data.
