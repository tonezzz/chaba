# Dispatch outcome — corporate-group-registry-v1-canonical-th-afcd69

Built the canonical Thai corporate-group registry (OPS-2525) per Tony's
2026-12-15 directive. Attempt 2 (executor=devin after opencode lane
stage-mismatch refusals — a routing failure, no code fix needed).

## What changed (2 commits on dispatch/20261215-200945-...-keep)

- `docs/ssot/trading/groups.yaml` + `groups.json` — canonical registry,
  schema `chaba.group-registry/v1`: **65 filing-verified groups**, 265
  shareholder edges with pct + bookCloseDate, controller_type enum
  (royal_establishment/state/family_conglomerate/founder/
  foreign_controller/mixed/widely_held), member roles
  parent/subsidiary/sibling/jv/associate, `military_linked_board`
  attribute. Indexed in `docs/ssot/ssot.index.yml`.
- `scripts/group-registry/` — `harvest_set_api.py` (playwright+xvfb
  Incapsula-warmed harvest of SET major-shareholders + board APIs,
  cache `data/group-registry/` gitignored), `groups.seed.yaml`
  (curated seeds verified against filings), `build_registry.py`
  (alias-matched edge extraction + coverage + `ticker_aliases` for
  renamed symbols).
- `docs/reports/group-registry-2026-12-15.{md,json}` — coverage report.
- `docs/ssot/jobs/trading/2026-12-15-group-registry-quarterly-refresh.yml`
  — keep-searching loop proposal (quarterly re-harvest + diff + card
  comms deltas).
- `.gitignore`: `.venv-*/` for the harvest venv.

## Result / coverage

Universe = SET100 latest roster ∪ VI top-80 turnover = 105 tickers.
**103/105 resolved (98.1%)**: 102 mapped to groups + THCOM resolved via
rename alias. Canonical members 88 (83.8%); associate-only 13.
Unclassified **0**; widely-held honest gaps: BH, PTG, STECON.
THCOM's 404 was not a gap — Thaicom renamed to Gulf Space Technology
(GST) effective 2026-09 and is Gulf-controlled (Gulf Technology
Holdings 41.47% per GST filing); SET100 PIT roster still carries the
old symbol.

≥8-family seed requirement exceeded: ptt, scc, scb (royal_establishment
via documented Crown-name holder lines), cp, central, gulf, minor, tcc,
landhouse, bts, jmart, wha + state SOEs + foreign-controller names —
all verified against harvested Form 56-1 (>5%) disclosures, not memory.
Notable filing-verified corrections vs wave-3 map: AWC→TCC (not
state), ADVANC→Gulf, GLOBAL→SCC orbit, ITC→Thai Union, GFPT ex-Gulf.

## How to verify

```
python3 scripts/group-registry/build_registry.py --date 2026-12-15
# -> groups={65} edges=265 mapped=104/105 canonical=90 wh_unmapped=3 uncl=0
```

Raw harvest cache regenerable via
`xvfb-run -a .venv-harvest/bin/python scripts/group-registry/harvest_set_api.py --refresh`
(venv untracked; needs `pip install playwright` + system Chrome).

## Lessons

- SET Incapsula blocks curl but `/api/set/stock/{T}/shareholder` and
  `/api/set/company/{T}/board-of-director` work via a warmed playwright
  session; military titles (e.g. "Police Captain") appear in board data.
- SET tickers rename (THCOM→GST 2026-09): a 404 on both endpoints is a
  rename signal — check for a successor symbol before calling it a gap.
- YAML 1.1 parses bare `TRUE`/`FALSE` member tickers as booleans —
  coerce with `str(t).upper()`.
- Coverage metrics must intersect members with the universe — seed
  members outside the universe (BAY, THBEV) silently inflate counts.
