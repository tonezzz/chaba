# sector-mom12 — PIT membership gating audit — 2026-12-15

Card `edge-exhaust-sector-mom12-pit` (OPS-2537) · Machine-readable
artifact: `sector-mom12-pit-2026-12-15.json` (same dir) · Ledgers:
`ledger_{sector,industry}_{eop,bop}_mom12_regime6m[_global]_pit-20261215.csv`
(same dir). Audit script: `experiments/gold-thb-usd-causality/
research/set_sector_pit_audit.py`. Research-only — live
`~/set-eval/paper` ledgers untouched.

**Question:** the live sector-mom12 ledger shows **+358.3% / Sharpe
0.55** vs SET bench +112.1% (2007-01→2026-12, regime6m gate, mark-only
sector-level EW). The card suspected the universe was ungated
("stock eligible before it joined the index and forever after
delisting"). How much of the return is PIT-membership inflation?

## Verdict

**No collapse — do NOT retire.** The edge survives true PIT gating,
and the residual timing flaw found was *anti*-conservative: the
beginning-of-month (BoP) gated rescore is slightly **better** than
the published insample on every book tested.

| book | insample (EoP) | PIT-gated (BoP) | Δ total | excess vs bench | collapse |
|---|---|---|---|---|---|
| sector-fine base regime6m | +358.3% / 0.55 / −44.1% | **+362.7% / 0.56 / −37.4%** | +4.4pp | +244.1→+248.5pp | **−1.8%** |
| sector-fine + global overlay | +206.9% / 0.53 / −35.6% | **+236.9% / 0.57 / −26.1%** | +30.0pp | +92.7→+122.7pp | **−32.4%** |
| industry (coarse) base | +321.5% / 0.55 / −46.2% | **+392.0% / 0.60 / −39.9%** | +70.5pp | +207.3→+277.8pp | −34.0% |
| industry + overlay | +306.8% / 0.67 / −29.5% | +320.0% / 0.68 / −27.2% | +13.3pp | +192.6→+205.8pp | −6.9% |

Bench = SET buy-hold (+114.2% over the same extended window; the live
summary's +112.1% ends 2026-12-11, one fetch-cycle earlier). Negative
"collapse" = BoP earned *more* excess, not less. Window 2007-01-31→
2026-12-14, 239 monthly rows, 137 invested months — identical trade
dates in both variants (the EoP→BoP change moves *which members* earn
each month, never *when* the book is invested).

## Task 1 — what the universe actually is

- **`set_pit_stocks/` = union of SET50+SET100 PIT members + 5 index
  series.** `live/fetch_set_pit_stocks.py::symbols()` harvests every
  symbol in `set_constituents_pit.csv` — whose only `index` values are
  `SET100` (5,398 rows) and `SET50` (2,699) — plus EXTRA
  `{SET, SET50, SET100, SETHD, MAI}`. On disk: 290 stock CSVs + 5
  index CSVs = 295 files; every file is a PIT symbol or an index
  (`files not in pit: 0`). 33 PIT symbols have **no price file**
  (siamchart archive gaps — mostly pre-2015 departures like BGH/TUF/
  KEST; only 7 carry a known sector code and all left membership by
  end-2007 → immaterial to the window).
- **`set_pit_sectors.csv` is a CURRENT-only snapshot — confirmed.**
  `live/fetch_set_sectors.py` docstring: "Classification is a CURRENT
  snapshot — SET rarely reclassifies and no PIT classification archive
  exists." `status` = current listing state: 228 `Listed`, 51
  `Delisted` (these DO retain sector codes — good), 42 blank-status →
  `UNKNOWN`, plus KK listed-but-UNKNOWN. The same sector code is applied
  to a name's entire history → genuine point-in-time sector-mapping
  gap, unfixable without an archive (none exists at SET).

## Task 2 — the actual PIT gap found (and fixed in the audit)

The card's premise was **partially stale**: `research/
set_sector_rotation.py` already gates membership — `build_group_returns`
restricts each month to `members_at(uni, d)` (SET50∪SET100 PIT
intervals) and requires the raw series live within 45d at both month
ends. The +358.3% ledger (written 2026-12-14 10:58, after the eval
commit 10:36) was produced by exactly this code — verified: my lag-0
panel rebuild is cell-identical to `sr.build_group_returns` and the
EoP rescore reproduces +358.3%/0.55/−44.07 bit-for-bit.

The real residual flaw is **membership timing**: the group return for
month (me[k−1]→me[k]] is weighted by `members_at(me[k])` —
*end-of-month* membership. Next month's additions/removals leak into
the just-finished month (incl. index-inclusion pops). The codebase's
own PIT convention — `live/set_pit_factor_paper.py` — gates at the
**rebalance date** = beginning of the earned month. The audit rebuilds
G and ew_all with that BoP convention (membership at me[k−1] for the
return ending me[k]; the earned month (d→d_next] is then weighted by
`members_on(d)` — literally the card's spec) and re-runs **both** the
base book and the global-overlay book through the unchanged live
`run()` loops.

Materiality of the fix: 789/26,301 member-months (3.0%) differ between
EoP and BoP rosters; 696 of those have a known sector → 349/4,091
group-month cells change (8.5%), mean |Δ| ≈ 1.96pp, max 28.1pp (one
small-group month). Empirically the leak was *mildly negative* for the
strategy — BoP is slightly better everywhere.

## Task 3 — collapse test

Excess vs SET bench **grew** under BoP on every book (see table):
collapse is negative — far below the 50% retire threshold. The edge is
not a membership-lookahead artifact. **Recommendation: keep
sector-mom12 in the paper lane; do not retire.** Forward OOS ledger
continues unaffected (live job untouched).

## Task 4 — index-level variant

No SET sector-index price series exists in the lab (`data/` holds only
stock CSVs + the five broad index rows; `fetch_set_sectors.py` pulls
classification, not sector-index bars). Per the card's fallback, the
sector EW of PIT members *is* the index-level proxy — which is exactly
the G panel audited above. As a granularity robustness check I also
ran the coarse `industry` level (~7 groups): it beats fine-sector on
the BoP gate too (+392% base), so the result is not an artifact of the
~16-way split.

## Residual biases — bounded, disclosed, not fixed here

1. **Sector map is current-only (the real remaining gap).** 7.55% of
   member-months (26,301 total, 2005-02→2026-12) are excluded from
   group returns as UNKNOWN-sector — concentrated early (up to 22%/mo
   in 2005, ~84% live coverage that year vs ~99% by 2020-26). The
   excluded names are measurably worse: EW −0.135%/mo vs +0.365%/mo
   for classified members (cum −70% vs +40%) → exclusion **flatters**
   sector returns ~0.5pp/mo × ~7.5% share ≈ a few tenths of a pp/yr —
   small vs the ~1pp/mo excess, worst in the earliest years.
2. **Effective universe coverage:** 94.4% of member-months have a
   live+finite return (feeds ew_all); the rest are no-file/suspended/
   mid-month delistings — same convention as the rest of the lab.
3. **Unadjusted prices** in `set_pit_stocks` — flagged per card;
   owned by `trading-corporate-action-total-return`, not fixed here.
4. **Delisting:** a member whose series ends simply stops contributing
   (no terminal-loss term) — generous vs real SET delistings, same
   convention as `set_pit_factor_paper.py` without `--delist-haircut`.

## Optional follow-ups (not done — out of scope)

- Adopt the BoP membership lag in `set_sector_rotation.py` for any
  *future* ledger regeneration — immaterial (±5pp over 20y) but strictly
  more correct; do NOT rewrite the running OOS ledger's history.
- If sector rotation graduates beyond paper, a PIT sector-classification
  archive is the missing data product (SET publishes no history; would
  need wayback/factsheet mining — cardable if wanted).

## Reproduce

```bash
cd experiments/gold-thb-usd-causality
# data/ is gitignored — copy set.csv, set_pit_sectors.csv,
# set_constituents_pit.csv, set_pit_stocks/, {bovespa,msci_em,ftse}.csv
# from tony-dell:~/CascadeProjects/chaba/.../data/ first
~/CascadeProjects/chaba/experiments/gold-thb-usd-causality/.venv/bin/python \
    research/set_sector_pit_audit.py --out docs/reports/edge-exhaust
```

Self-check built in: lag-0 panels must equal `sr.build_group_returns`
cell-for-cell or the script aborts.
