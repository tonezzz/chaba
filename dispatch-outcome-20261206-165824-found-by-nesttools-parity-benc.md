# Dispatch outcome — ada-dev-lane-down-since-1127 (2026-12-06)

## Verdict: option (c) — repoint, not restart/retire

The card framed a binary: (a) restart+re-enable ada-dev.service on
idc03, or (b) mark the lane retired in ssot.tools.yml. Live+SSOT
evidence shows neither is correct:

- **SYS-0151** migrated ada-dev + ada-kk-dev idc03 → tony-omen on
  2026-11-18 (stacks/tony-omen/ada-dep-gate, line-lane job doc).
- **OPS-1511/MEM-1511** (owner decision 2026-11-27, job doc
  `docs/ssot/jobs/infrastructure/2026-11-27-idc03-swap-workload-reclaim.yml`)
  stop+disabled the idc03 twins to reclaim swap. Restarting idc03:8005
  would undo an explicit owner decision and re-add ~750MB RSS to an
  overloaded 4-core box.
- The lane is **alive on tony-omen**: `ada-dev.service` active+enabled,
  uvicorn bound to tailnet IP `100.75.102.88:8005` only (loopback
  refuses — per-unit bind addr mattered), `/api/health` ok:true,
  `/api/tools` returns 150 tools.
- Marking the lane retired would falsify the registry — the lane
  exists and serves scenario suites (`ADA_LIVE_URL=ws://100.75.102.88:8005`).

## What changed (commit ad0f5265442 on dispatch/20261206-165824-…)

- `scripts/nesttools/parity-scorecard.py` — `ADA_UNITS` entries now carry
  `host`+`bind`; ada-dev probes ssh tony-omen and curl
  `http://100.75.102.88:8005`. `util_ada_voice` → `util_ada_calllogs(host)`;
  ada-dev gets a real 14d call-log census on omen (shared dir with
  ada-kk-dev — noted). Fixed latent crash: `OUT_DIR.mkdir` before the
  partial-cache write (`run` died on hosts lacking reports/nesttools-parity/).
- `evals/nesttools-parity/fixtures.yml` — header documents ADA_UNITS
  resolution; ada-dev `ha-read`/`ha-write-gate` → `kind:none`
  (`no_ha_backend_on_dev_lane`; verified live the lane returns a handled
  "HOME_ASSISTANT_TOKEN is not set" error — no HA backend by design,
  matching the ada-ocb `no_ha_surface_on_bridge` precedent).
- SSOT: `ssot.tools.yml` lane vocab, `ssot.services.yml` ada-dev entry
  (host tony-omen, host_port 100.75.102.88:8005, do-not-reenable note),
  `ssot.routes.yml` services.ada-dev repointed + idc03 serve mount and
  `/ada-ws/dev` public edge annotated dead; `routes.json` regenerated.
- Job doc: `docs/ssot/jobs/mcp-tools/2026-12-06-ada-dev-lane-repoint.yml`.
- Drive-by fix: pre-existing YAML syntax error in
  `2026-12-06-nesttools-parity-scorecard.yml` (unparseable since
  0da8e38a61a) — file now parses.

## Verified result

`python3 scripts/nesttools/parity-scorecard.py run --lanes ada-dev --date verify-ada-dev-repoint`

- coverage **88.7% (63/71)**, live_status ok — was **0% (0/71)**
- parity **9 pass / 1 fail / 3 no_surface** — was **12 probe_error**
- utilization **2526 calls / 14d** on omen call-logs
- the 1 parity fail (`memory-search`, mddb degraded timeout) is the
  already-carded `ada-memory-search-mddb-timeout` — same root cause as
  the ada-voice fail, not new.
- remaining gaps (8 declared_not_live + 11 live_undeclared) are real
  registry drift, same class as carded `nesttools-parity-registry-drift`.

Artifact: `reports/nesttools-parity/verify-ada-dev-repoint.{json,md}`
(gitignored, host-local). Next full `run` + `publish` refreshes
Reports:NestTools-Parity.

## Open items (in job doc)

- idc03 tailscale serve still mounts `/apps/ha/ada-dev` → dead :8005
  (harmless 502; one-line removal whenever).
- Public edge `/ada-ws/dev/*` is a dead chain — repoint-to-omen vs
  retire-public-dev-URL is Tony's call, low urgency.
- `stacks/web/public/apps/roster/index.html` still links the dead
  idc03 ada-dev URL.
- Repo copy of `scenario-provider-gate.py` lacks `--live-url` (deployed
  copy has it) — drift to check before editing.

lessons:
- A "lane down" scorecard finding can mean "lane moved" — check
  stacks/*/ada-dep-gate + swap-workload job docs before restarting.
- ada-dev on tony-omen binds tailnet IP only; loopback probes fail on
  an active unit — per-unit bind addr is required, not just host.
- parity-scorecard.py `run` crashed without reports/nesttools-parity/
  present — OUT_DIR.mkdir must precede the partial-cache write.
- fixtures.yml port/env fields are documentation only; ADA_UNITS in the
  script is the single source of truth for probe targets.
