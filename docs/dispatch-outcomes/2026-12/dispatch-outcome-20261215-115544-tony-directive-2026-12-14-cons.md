# Dispatch outcome — contract-intelligence-pipeline-governmen-b10102 (OPS-2449)

Attempt 3 (prior two failed on provider rate-limits/host overload, no work
output). Built the full contract-intelligence pipeline per Tony's
2026-12-14 directive + same-day scope expansion to ALL projects.

## What changed (commit 77ec1c2d3ae, 18 files)

- `experiments/contract-intel/live/contract_store.py` — SQLite WAL catalog
  at `data/contract-intel/contract_events.db` (gitignored host state) +
  JSONL export; idempotent upsert keyed on sha1(date|type|issuer|value|
  source_url) per spec; schema carries project_type + lifecycle so the
  sibling FDI card can consume it.
- `contract_govradar.py` — collector for gov-radar.app, a working
  server-rendered mirror of the official e-GP system (the real portal,
  gprocurement.go.th, is behind F5 BIG-IP ASM — documented blocked in
  `contract_sources.json`). Stage pages tor|invite|awarded, ~15s pacing
  (bursts get 403), Thai BE dates + บาท parsing. Live run: 150 events,
  0 errors.
- `contract_set_news.py` — SET `/api/set/news/search` over the ~39-name
  watch universe via the proven xvfb+playwright warmed-Chrome Incapsula
  pattern (gold-thb .venv on tony_dell); also refreshes `set_names.json`
  (TH/EN names + sector) for Thai-name matching.
- `contract_rss.py` — The Standard + Bangkok Post business RSS keyword
  filter; covers private-project news (malls/airports/tourism per the
  scope expansion). Live run: 8 matched items.
- `contract_scan.py` — match engine (EN short-name + Thai-name aliases
  with Thai-letter boundary checks — 'ปตท.' doesn't false-hit PTTEP),
  SET PIT-sector tagging, sector-value-per-quarter aggregation,
  watchlist hits (held + buy/watch verdicts + watch_peers), top
  awards/bids tables, and deduped board-api `/inbox` alerts for held/
  watch names with ≥100M THB events in 7d.
- `contract_sources.json` — source registry (live|blocked|planned per
  source with verified method + gaps). This is the "ever expanding
  coverage systematically" mechanism: new coverage = a row + thin
  collector. BOI promoted-projects and sector authorities (MRTA/EXAT/
  ports) are documented as planned/blocked follow-ups.
- `scripts/contract-intel-commit.sh` — pathspec commit twin of
  vi-paper-commit.sh (CHABA_ROLE_COMMIT_OK + git-safe-push).
- `docs/ssot/infrastructure/ssot.jobs.yml` — `contract-intel-collect`
  (tony_dell daily 06:30 ICT: govradar+rss+scan+commit, rc-aggregating
  so one failure never blocks the rest) and `contract-intel-setnews`
  (06:50, xvfb-run under gold-thb venv, 45m timeout).
- Rendered units committed: `systemd/generated/tony_dell/contract-intel-
  {collect,setnews}.{service,timer}`; `render-jobs.py --check` OK
  (503 jobs, 8 hosts), `render-jobs-catalog.py` regenerated
  (absorbed unrelated pre-existing idc03 catalog drift — expected).
- Runbook: `docs/ssot/jobs/experiments/2026-12-15-contract-intel-pipeline.yml`.
- First scan committed: `docs/reports/contract-intel-2026-12-15.{md,json}`
  — 158 events; sector table (energy 13.6B, transport 10.4B, other 9.5B,
  healthcare 4.3B THB in window); watchlist hit: PTT.BK award.

## DONE-WHEN status

- ≥2 sources collecting: YES — govradar + RSS verified live locally;
  SET news collector written + compile-checked, first real run on timer
  (playwright/chrome only exist on tony_dell; con01 can't exercise
  Incapsula).
- First scan report: YES — committed.
- ssot.jobs.yml declared + rendered: YES. **Installed/running: NOT YET —
  dispatch worktrees can't install units.** Per jobs-units-converge.yml
  (landed same day), committed `systemd/generated/` manifests
auto-install on tony_dell via the daily converge-check after merge +
chaba-repo-sync; alternatively `render-jobs.py --host tony_dell
--install`. Card stays in review until timers fire — expected.

## Verify

- `docs/reports/contract-intel-2026-12-15.md` — the scan.
- On tony_dell post-install: `systemctl --user list-timers
  'contract-intel-*'`; logs at `~/contract-intel/{collect,scan,set-news}.log`;
  catalog at `~/CascadeProjects/chaba/data/contract-intel/`.
- `python3 -m pytest tests/ops/test_render_jobs.py` — 44 passed.

## Follow-ups (documented, not done)

- gov-radar Pro tier unlocks all award winners + bidder lists (spend
  gate — flagged, not purchased).
- Official e-GP playwright collector (F5 ASM) if gov-radar gaps matter.
- Sector-authority sources (MRTA/EXAT/ports/airports) + BOI feed —
  each is a sources.json row + thin parser.
- vi-paper-monitor weekly-report integration for held-name contract
  events (v1 uses the daily report + inbox alert).

lessons:
- gov-radar.app rate-limits bursts with HTTP 403 (~60s+ penalty); 15s
  pacing + 60/90/120s backoff is required, not optional.
- Thai alias matching needs letter-boundary checks: 'ปตท.' substring-
  matches inside 'ปตท.สำรวจและผลิตน้ำมัน' (PTTEP) — boundary test on
  Thai alnum edges fixed both false-positive and false-negative.
- SET news/search page param is ZERO-indexed and perPage>20 silently
  returns empty — copy the enum_set_filings.py conventions exactly.
- The card comms SCOPE EXPANSION text is truncated mid-word in the
  board store itself ('property developer p…') — treat contract_
  sources.json + runbook as the authoritative expansion record.
