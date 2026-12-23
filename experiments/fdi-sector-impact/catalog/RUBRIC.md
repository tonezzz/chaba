# FDI / project-announcement event catalog — rubric v1

Generalizes the OPS-2449 contract-intel idea (BOI promotions ARE foreign
factory announcements) into a cross-country event schema. Consumes, does
not duplicate, the contract-intel catalog format — that card never
merged, so this schema is standalone but keeps the same spirit: dated,
verifiable, public announcements with sector/lifecycle tags.

## Canonical event schema (one JSON object per line)

| field | type | notes |
|---|---|---|
| `id` | str | `<mkt>-fdi-<yyyymm>-<slug>` e.g. `th-fdi-202503-sunwoda` |
| `market` | str | target country of the investment (`TH`, `US`, ...) |
| `date` | str | YYYY-MM-DD the information became public (announcement/approval/commissioning) |
| `direction` | enum | `inbound` (foreign -> market) / `outbound` (market -> foreign) |
| `project_type` | enum | `fdi_investment` (default), `capex_expansion`, `jv_project` |
| `investor` | str | investing entity (operating co or parent) |
| `investor_home_country` | str | ISO-ish (`CN`,`JP`,`US`,`SG`,`TW`,`TH`,...) or `null` if undisclosed/consortium |
| `target_country` | str | where the asset is built (== market for inbound) |
| `target_sector` | str | free-text sector (`ev_battery`,`data_center`,`smart_appliances`,...) |
| `sector_tags` | list | controlled tags driving basket mapping: `estates,construction,fitout,power,operations,suppliers,logistics,utilities,banks,autos,electronics,telecom,healthcare,tourism,data_center` |
| `baskets` | list | proxy baskets to test in the event study (from sector_map.yml) |
| `chain_position` | int | 0=estates/land, 1=construction+materials, 2=fitout/electrical/power, 3=operations+suppliers, 4=utilities/banks/logistics — used by chain-ordering test |
| `value` | num | announced investment value |
| `value_ccy` | str | `THB`,`USD`,... |
| `value_thb` | num|null | normalized THB where derivable (fx ~36.5/USD for TH events) |
| `jobs_projected` | int|null | announced job creation |
| `location` | str|null | province/estate/city |
| `lifecycle` | enum | `announced`,`approved`,`under_construction`,`commissioned`,`cancelled`,`scaled_back` |
| `first_of_kind` | bool|null | first-of-category in the market (e.g. first cell plant) |
| `source` | str | URL of primary/authoritative source |
| `note` | str|null | caveats: batch approvals, estimates, JV partners |

## Inclusion rules

1. **Public, dated, verifiable** — day-precision date required for the
   event study; month-precision items are NOT cataloged here (they go to
   activity counts only if a collector supplies them).
2. **Project announcements, not market moves** — BOI promotion approvals,
   company capex/FDI press releases, SET filings, commissioning news.
   Earnings mentions and analyst speculation are out.
3. **Lifecycle honesty** — `cancelled`/`scaled_back`/`commisioned` events
   stay in the catalog; the study reports them separately because
   announced-but-never-built projects are noise, not signal.
4. **Thai outbound (`direction: outbound`)** — Thai-domiciled companies'
   foreign capex/acquisitions (CP, ThaiBev, SCG, CPF, Thantawan...).
   These test the "vice versa" leg: does Thai outbound capex move Thai
   sectors (via the investing company) or the host market?

## Known limitations

- TH coverage is **news/BOI-PR seeded**, not exhaustive — BOI approves
  hundreds of projects/year; this catalog holds the day-precision,
  value-tagged subset. `coverage` is disclosed in the report.
- Sector baskets are **hand-mapped proxies** (sector_map.yml), not the
  official SET taxonomy — set_pit_sectors.csv lives on tony-dell behind
  Incapsula. Some tickers are preferred shares (*19/*80 suffixes) where
  the common is not in the siamchart archive.
- `value` mixes committed capex, promotion-package values, and announced
  plans — units are documented per event; activity regressions use
  rank/count robustness alongside raw value.
