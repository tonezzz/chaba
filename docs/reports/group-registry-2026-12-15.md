# Corporate-group registry v1 — coverage report (2026-12-15)

Card `corporate-group-registry-v1-canonical-th-afcd69` (OPS-2525;
Tony directive 2026-12-15: *"keep continuously expanding to cover more
groups, how can we catalog them and keep searching? shareholders name
surely can tell a strong relation."*).

Canonical artifact: **`docs/ssot/trading/groups.yaml`** (+ `groups.json`
mirror), schema `chaba.group-registry/v1`. Machine-readable coverage:
`docs/reports/group-registry-2026-12-15.json`.

## Data source

SET official API, Incapsula-warmed session (same technique as
`fetch_set_bulk.py`):

- `/api/set/stock/{T}/shareholder?lang=en` → `majorShareholders[]`
  (top-10 with `percentOfShare`, `isThaiNVDR`) + `bookCloseDate` — the
  Form 56-1 annual book-close the filing discloses (>5% table).
- `/api/set/company/{T}/board-of-director?lang=en` → director names +
  positions (military titles visible, e.g. "Police Captain ...").
- `/api/set/stock/{T}/info?lang=en` → nameEN/nameTH/sector/market cap.

Raw cache (gitignored, regenerable): `data/group-registry/set-api/*.json`.
Harvest: `scripts/group-registry/harvest_set_api.py` (xvfb + system
Chrome + playwright). Builder:
`scripts/group-registry/build_registry.py` — merges
`scripts/group-registry/groups.seed.yaml` (curated, filing-verified)
with the cache and emits the canonical yaml/json + this coverage JSON.

**Universe** (`data/group-registry/universe.json`): SET100 latest
roster (100 names, `set_constituents_pit.csv`) ∪ VI top-80 turnover
(80 names, siamchart EOD median turnover, `vi-score.py` convention) =
**105 unique tickers**. Supplemental harvest: BAY, KK, THBEV.

## Coverage headline

| metric | value |
|---|---|
| universe size | 105 |
| mapped to a group (any role) | **102 (97.1%)** |
| + renamed ticker resolved | **THCOM → GST** (Gulf Space Technology, renamed 2026-09; Gulf Technology Holdings 41.47% per GST filing) |
| **total resolved** | **103/105 (98.1%)** |
| canonical members in universe (parent/subsidiary/sibling/jv) | 88 (83.8%) |
| associate-only memberships | 13 |
| unclassified | **0** |
| widely-held unmapped | 3 — BH, PTG, STECON |
| groups defined | **65** |
| verified filing edges | **265** |

Controller-type mix: founder 23, family_conglomerate 15,
foreign_controller 9, widely_held 7, state 6, mixed 3,
royal_establishment 2 (+ `military_linked_board` attribute flags).

## Seed families verified against filings (≥8 required — 12 core + extras)

| group | controller_type | filing evidence (bookClose dates) |
|---|---|---|
| ptt | state | MOF 51.38% of PTT; PTT→PTTEP 63.79 / TOP 45.03 / IRPC 45.05 / GPSC 47.27 / OR 75.0 / PTTGC 45.18 |
| scc (ex-SCG) | royal_establishment | Crown-name holder 33.64% of SCC; Siam Cement→SCGP 72.12%; SCG Distribution→GLOBAL 32.94% |
| scb | royal_establishment | Crown-name holder 23.58% of SCB (largest single) |
| cp | family_conglomerate | CP Merchandising→CPALL 30.42; CPALL→CPAXT 34.92 + Siam Makro 25.0 + CP Holding 16.0; CP Group→CPF 27.76 |
| central | family_conglomerate | Central Holding→CPN 26.21; Central Dept Store→CRC 35.06; Teang Chirathivat→CENTEL 5.0 |
| gulf | family_conglomerate | Sarath 29.28% + Gulf Capital 8.0% of GULF; Gulf Dev→ADVANC 40.44 + KBANK 9.99; Gulf Tech→GST 41.47 |
| minor | founder | Minor Holding (Thailand)→MINT 16.16% |
| tcc | family_conglomerate | TCC Corp→BJC 45.68 + TCC Holdings 29.32; TCC entities→AWC 44.96+29.98 |
| landhouse | family_conglomerate | LH→QH 24.98 + HMPRO 30.23; Quality Houses→HMPRO 19.87 |
| bts | family_conglomerate | Kanjanapas ~43% of BTS; BTS Group Holdings→VGI 44.75 |
| jmart | family_conglomerate | JMART Group→JMT 51.99 + SINGER 25.63; Rabbit→SINGER 24.16 |
| wha | family_conglomerate | Jareeporn 23.49% WHA; WHA Industrial Dev→WHAUP 70.45 |

Plus state SOEs (AOT 70% MOF, THAI 38.9% MOF, EGAT→RATCH 45%/EGCO
25.4%, FIDF→KTB 55.07%/BAM 45.79%, KTB→KTC 49.29%), foreign-controlled
(DELTA←Delta Electronics 42.85+12.71+5.54, BAY←MUFG 76.88,
SPRC←Chevron 60.56, CCET←Kinpo 49.99, TOA←Toa Group 29.99,
IVL←Indorama 65.69, AAV←AirAsia 40.70, AEONTS←AEON 35.14+19.24),
mixed JVs (TRUE coalition, TTB coalition, TASCO Colas/Tipco, TISCO),
and ~20 founder single-company groups.

## Notable corrections vs prior maps (wave-3 CSV)

- **AWC belongs to TCC** (TCC Business Mgmt 44.96% + TCC Retail
  29.98%) — not state; the wave-3 map didn't include it.
- **ADVANC is Gulf-controlled** (Gulf Development 40.44% largest
  holder; Singtel 19.1% foreign block) — wave-3 didn't group it.
- **GLOBAL (Siam Global House) is SCC orbit** (SCG Distribution
  32.94%).
- **ITC is Thai Union's** (TU Group 79.30%).
- **DIF is TRUE's fund** (TRUE 20.56%).
- **VGI→JMART 13.60%** cross-group edge (BTS orbit holds Jaymart
  stake) — recorded as edge, groups kept separate.
- **GFPT has NO Gulf entity in its FY2026 top-10** — possible
  divestment; kept as widely_held with a verify note, removed from
  Gulf group vs wave-3.
- **OSP shows Osathanugrah-family holders ~40%** — associate of
  landhouse (control unverified).
- **OSP/CENTEL/MINT/WHA** all carry Niti Osathanugrah personal
  stakes (3–24%) — cross-group individual edges recorded.

## Royal-establishment tagging (per spec: perception + documented shareholding)

- `royal_establishment` groups: **scc** (Crown-name 33.64%), **scb**
  (Crown-name 23.58%). Confidence medium — the filing shows the
  monarch's name directly as largest/single holder; Crown Property
  Bureau links are literature-level, noted not asserted.
- State names that are often conflated with "royal" (MOF-controlled
  PTT/AOT/THAI, FIDF banks) are `state`, kept distinct.
- `military_linked_board` attribute (Tony scope-add): set where the
  SET board-of-director API shows active/retired flag officers —
  PTT, AOT, THAI, AEONTS, GUNKUL, MTC, PRM, SAWAD, PR9 (ex-police
  chief Boriharn Singarom on board). This is board-background
  evidence, not controller classification.

## Honest gaps

- **THCOM** — SET API 404 because the issuer renamed to **Gulf Space
  Technology (GST)** with symbol change effective 2026-09; the SET100
  PIT roster still carries the old symbol. Resolved via
  `ticker_aliases` in the seed → Gulf group (GST filing: Gulf
  Technology Holdings 41.47%). Refresh the universe roster to drop
  THCOM / confirm GST membership on the next cycle.
- **BH, PTG, STECON** — top holder <30% and no identified controller;
  classified widely_held (low confidence — a concert party could
  exist below the >5% disclosure floor).
- **Arise Digital Technology** (TRUE's largest holder, 24.95%) —
  SPV whose controller isn't identifiable from filings alone; TRUE
  sits in `true-corp` (mixed) rather than CP.
- **GFPT** — ex-Gulf link unverifiable from current filing.
- **CBG/TFF/OSP/BLA associates** — family links are inferred from
  holder names + public record, marked confidence low/medium.
- Cross-shareholding *chains* (A→B→C) are recorded as direct edges
  with pct; ultimate-control rollup is left to consumers (the edge
  list supports it).

## Keep-searching loop (proposal)

`docs/ssot/jobs/trading/2026-12-15-group-registry-quarterly-refresh.yml`
— quarterly job: re-run `harvest_set_api.py` over the current
universe, `build_registry.py`, diff `groups.yaml` (append-mostly:
new edges/members versioned by `bookCloseDate`; removed edges kept in
git history), regenerate this report, and file deltas as card comms.
New listings enter via the VI universe refresh (siamchart top-80 +
SET100 roster reviews) — the harvest covers whatever the universe
yields; tickers with no filing simply stay unclassified.

## Verify

```
python3 scripts/group-registry/build_registry.py --date 2026-12-15
# -> docs/ssot/trading/groups.{yaml,json} + this coverage json
xvfb-run -a .venv-harvest/bin/python scripts/group-registry/harvest_set_api.py --refresh
```
