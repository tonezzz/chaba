# Dispatch outcome — corporate-group-linkage wave-3 (2026-12-15)

Card: `corporate-group-linkage-wave-3-do-listed-fefd7e`
Commit: `c9112d03500` on `dispatch/20261215-114456-tony-directive-2026-12-15-what` (not pushed).

## What was built

**1. Group map** — `docs/reports/corporate-group-map-2026-12-15.csv`:
9 Thai listed corporate families with per-edge confidence notes —
PTT (PTT, PTTEP, TOP, IRPC, GPSC, OR, PTTGC), SCC ex-SCG (SCC, SCGP,
SJWD, SCGD, SCGC), CP (CPF, CPALL, CPAXT), Central (CPN, CRC, CENTEL,
CBG), Bangchak (BCP, BCPG, BSRC), Minor (MINT, MINTF), Gulf (GULF,
GFPT, INTUCH), TCC (THBEV→Y92.SI, BJC), Land&House (LH, QH, HMPRO).

Verified corrections to the card's loose "PTT ecosystem" list:
- OR.BK = Bangkok Petroleum, **is** PTT group (PTT holds 75% — PTT
  investor deck 2026-02).
- BCPG.BK = Bangchak Power — Bangchak group (BCP parent), not PTT.
- APT.BK = AP (Thailand), a property developer — excluded, belongs to
  property_dev.
- SCG renamed **SCC**; listed subs SCGP, SCGJWD (trades as SJWD),
  SCGD, SCGC.
- INTUCH merged into GULF 2025-04-01 (zero post-merger overlap).
- ThaiBev's primary listing is SGX:Y92 (SET line is NVDR) — bars via
  Y92.SI alias.

**2. Lead-lag test** — `docs/reports/corporate-group-linkage-2026-12-15.{md,json}`,
generator `experiments/gold-thb-usd-causality/research/corporate_group_linkage.py`.
Same machinery as OPS-2446/2459 (`industry_linkage.pair_test`:
partial-corr L_ret[t] vs F_ret[t+k] controlling outcome-window SET
return + follower 3m momentum, strict spec adds contemporaneous,
Newey-West t, BH-FDR q=0.10) but the discriminating null is
**cross-group** pairs (776 pairs, 576 usable). 74 within-group pairs,
2011-2026 monthly returns.

**Verdict: DEAD.** parent→sub mean pc lag-1 = -0.008 (|pc| 0.074) vs
null sd 0.109; PTT→subs is a coin flip. 4 FDR-significant hits, all
reverse-direction or artifacts: HMPRO→LH +0.275 (subsidiary leads
parent — liquidity artifact), CPN→CRC -0.291 (negative),
INTUCH→GFPT -0.148, GULF→GFPT -0.086. Within-group contemporaneous
corr 0.28-0.73 is real but is beta, not sequence — same
co-move-vs-lead honesty caveat as waves 1-2.

**3. Event propagation lite** — ~8 earnings windows per leader
(Yahoo timeseries caps at ~8 quarters; deeper needs SET filing dates
via the playwright path). Member↔leader daily correlation is *lower*
inside earnings-filing windows than outside for nearly every pair;
same/next-day abnormal returns on proxy announcement days ≈ 0. No
detectable same-day spillover on free data.

**4. vi-assess drafts** — `docs/reports/assessments/{IRPC,OR,BCPG,APT,SCC}.BK-2026-12-15.md`
(+index). OR/APT had no scorecard row (sparse blocks 2-3, disclosed);
network fetch filled business/price metrics.

**5. Trail** — `docs/ssot/jobs/trading/2026-12-15-corporate-group-linkage.yml`.

## Data plumbing notes (for reruns)

- Prices: Yahoo chart API adjclose 2010→now, cached in
  `experiments/gold-thb-usd-causality/data/group-linkage/bars/`
  (gitignored). **Thai tickers need `.BK` suffix** — bare `CPF`
  resolved to an unrelated US listing.
- Yahoo lacks/truncates: GULF (post-merger only), INTUCH (delisted in
  merger), MINTF, SCGC, THBEV, BSRC — siamchart EOD archive harvest
  (`harvest_group_bars_siamchart.py`, raw close no dividend adj) covers
  GULF/INTUCH/BSRC/SJWD; THBEV via Y92.SI; MINTF/SCGC have NO free
  coverage (backfill candidates).
- Benchmark: `^SET.BK` chart API returns ~1 bar — used repo `set.csv`
  (copied from exec checkout into the gitignored data dir).
- Untestable pairs (<48 overlapping months): BSRC, SCGD, SJWD, CPAXT,
  CRC edges; INTUCH↔GULF post-merger.

## How to verify

```
cd experiments/gold-thb-usd-causality
uv venv .venv-research --python 3.12 && uv pip install --python .venv-research/bin/python pandas numpy scipy
.venv-research/bin/python research/corporate_group_linkage.py --out ../../docs/reports --prefix corporate-group-linkage-2026-12-15
```

Bars cache makes reruns fast; `--refresh-bars` forces refetch.
Assessments: `python3 scripts/vi-assess.py IRPC.BK OR.BK BCPG.BK APT.BK SCC.BK`.

## Follow-ups (not done, disclosed)

- Real event study needs SET filing/announcement dates (playwright
  weblink path — `fetch_set_filings_backfill.py` machinery).
- Group map feeds OPS-2463 (political alignment) and OPS-2447
  (linkage atlas) as specced.
- MINTF.BK / SCGC.BK price backfill into lab data.

lessons:
- Yahoo chart API needs `.BK` suffix for Thai tickers — bare symbols can silently resolve to unrelated US listings (CPF did).
- `^SET.BK` via Yahoo v8 chart returns ~1 bar; use the repo's `set.csv` SET index series instead.
- Yahoo TS_API quarterly types cap at ~5 latest points regardless of period1 — only ~8 quarters reachable; chunked yearly windows don't help.
- ThaiBev/MINOR-Food-style names may only exist as SGX primary listings or NVDRs — check exchange/alias before declaring no data (THBEV→Y92.SI worked).
- Siamchart EOD archive (siamchart.com/downloads/set-archive_EOD*.zip) covers SET names Yahoo lacks, but raw close only — no dividend adjustment.
