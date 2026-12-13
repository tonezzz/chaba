# Dispatch outcome — ada-voice-cms-reports-plane-sweep (MEM-0545 residue)

## What was done

Per-script MDDB plane audit + fix across the ada-voice repo (nested
dispatch worktree `.dispatch-ada-voice`, branch
`dispatch/20261213-102750-plane-sweep`, commit `06b4894`) and the chaba
repo (this worktree, commit `3e8d1a472de`).

Plane contract applied everywhere: `ada-cms-*`/`chaba-*`/`kb-*` →
`MDDB_CMS_URL` :11027; `ada-ha-scenario-reports`/`ada-ha-events-*`/
`yomi-digest` → `MDDB_OPS_URL` :11025; `ada-ha-bank-*`/`devin-handoff`/
`jobs`/`documents`-bank stay on :11023 memory (documents is CMS :11027).
Prefix sets mirror `backend/mddb_client.py` exactly.

### ada-voice (15 files)

- `scripts/report-distill.py`, `report-meta-check.py`,
  `tool-usage-report.py`, `ada/alias_hit_report.py` — `--mddb` default
  moved `MDDB_BASE_URL`(:11023) → `MDDB_CMS_URL`(:11027); all write
  `ada-cms-pages`.
- `scripts/nest-bench-update.py` — was a single `:11023` default for both
  reads and writes (the Dec-6 `nest-bench` straggler). Now `_base_for()`
  routes `ada-ha-scenario-reports` → ops :11025, `ada-cms-*` → cms :11027.
- `scripts/ada/cms_regen.py` — `--mddb` → CMS plane for registry+page;
  new `--ledger-mddb`/`ledger_mddb` param keeps the
  `ada-ha-bank-devin-handoff` job ledger on :11023.
- `scripts/scenario-live.py` — `_mddb_base` gained the ops plane (cms
  routing existed); `post()` closures in run_seed/cleanup route per
  collection; memory-plane collections fall back to the explicit
  `base_url` (:11023).
- `scripts/ops-health-report.py` — `post()` routes via
  `mddb_client.is_cms_collection`/`is_ops_collection` with per-plane
  `wait_for_routes`.
- `tests/bench/voice-bench-models.py` — scenario-report docs → :11025,
  CMS page publish → `MDDB_CMS` :11027.
- `tests/bench/report-opinion-mine.py`, `voice-bench.py`, `jev-bench.py`
  — defaults/docstrings aligned to ops :11025.
- `backend/doc_archive_client.py` — `documents` collection is CMS-plane;
  default was :11023 which returns `[]` (verified live). Now follows
  `MDDB_CMS_URL` → :11027 (`MDDB_BASE` env still overrides).
- `scripts/jev-retrain.sh`, `scripts/ci-scenarios.sh` — ops-plane
  :11025 endpoints/gates (`scenario-report.py` already defaulted
  `MDDB_OPS_URL`).

### chaba

- `scripts/ada/report-distill.py`, `scripts/ada/nest-overview.py` —
  `_base()` gained the `MDDB_OPS_URL` :11025 branch (cms routing already
  existed). These are the copies the con01 timers actually run.
- `docs/ssot/infrastructure/ssot.jobs.yml` — `jev-bench` and
  `ada-pi-orch-bench` `--mddb` args repointed :11023 → :11025;
  `MDDB_OPS_URL` pinned in `env:`; notes updated.
- `systemd/generated/con01/jev-bench.service`,
  `systemd/generated/tony_omen/ada-pi-orch-bench.service` — re-rendered
  via `scripts/render-jobs.py`.
- `systemd/ada-pi-orch-bench.service` — hand-installed tony_omen unit
  (declared source of truth in the manifest note): `--mddb` → :11025,
  `MDDB_OPS_URL` env added, comment updated.
- Job trail: `docs/ssot/jobs/ada/2026-12-13-mddb-plane-sweep-reports.yml`.

## Verification (dry runs / live reads)

- 67 unit tests pass: `test_cms_regen`, `test_alias_hit_report`,
  `test_tool_usage_report`, `test_mddb_client`, `test_doc_archive_tool`
  (run in a fresh `.venv` inside the worktree — the checkout has no
  committed venv).
- `nest-bench-update.py --dry-run` rendered the full scoreboard — 10
  `bench/orch-*` runs read live from :11025.
- chaba `report-distill.py --dry-run` rendered all 33 domain digests
  (live reads across all three planes).
- `report-meta-check.py` live run scanned 400 `ada-cms-pages` docs on
  :11027 (207 pre-existing meta-contract FAILs — content issue, not
  routing).
- `cms_regen` `registry_get`/`page_get` against :11027 returned the live
  `nest-bench` automation cfg + page. Full `--dry-run` stops at the CMS
  API (`127.0.0.1:8080` lives on idc03 — unreachable from con01,
  environmental).
- `doc_archive_client.doc_search("starboard")` returned real hits on
  :11027 (was `[]` on :11023).
- `ops-health-report.py` ran live end-to-end and published its report —
  verdict `failing` on 9 pre-existing flagged probes (unrelated).
- `scenario-live._mddb_base` unit-verified per collection.
- `python3 scripts/render-jobs.py --host con01 --check` → OK.

## Notes / not done

- No deploy/push per dispatch rules. Installed units pick up new
  ExecStart/env on next repo-sync/deploy; the tony_omen hand unit file
  in-repo is updated but the live `~/.config/systemd/user` copy on
  tony_omen still has the old `--mddb :11023` until someone installs it.
- `bench/orch-*` docs exist on BOTH :11023 (11, residue) and :11025
  (11) — :11023 copies are parked duplicates; prune is a separate ops
  decision.
- ~50 chaba scripts reference ops collections; only the card-listed
  runners + `nest-overview`/`report-distill` were audited. Other
  long-lived `:11023` defaults may remain (MEM-0545 residue).
- The four new `systemd/generated/tony_omen/*` files render-jobs
  produced for unrelated jobs were left untracked (out of scope).
- `.dispatch-ada-voice` gitlink left unstaged — dispatcher checkpoint
  convention (same as `0a303bff1cf`).

lessons:
- chaba `scripts/ada/report-distill.py` and ada-voice `scripts/report-distill.py` are DIFFERENT files — the con01 timer runs the chaba one; always check which copy a unit's ExecStart actually runs before editing.
- `documents` is a CMS-plane collection (:11027) even though it doesn't match the `ada-cms-` prefix — `backend/mddb_client.py` CMS_COLLECTION_EXACT is the authoritative list; prefix-only routers miss it.
- render-jobs.py writes `systemd/generated/<host>/` only when run without `--check`; YAML notes containing `): ` or `: ` inside plain scalars break the manifest parse — reword or quote.
- cms_regen's `--dry-run` still POSTs to the CMS API first — a regen_http_error on a remote host is environmental, verify plane routing via registry_get/page_get directly instead.
- ops-health-report.py has no --help; invoking it runs the full probe+publish live — budget for a real report write when "dry-running" it.
