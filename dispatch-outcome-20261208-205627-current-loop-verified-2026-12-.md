# Dispatch outcome — nesttools-fleet-findings-triage-loop (OPS-1907)

## What changed

Closed the detect->act gap for `open` MCP-fleet findings (card spec option C,
hybrid). The daily `mcp-fleet-report` job detected findings and annotated
human-owned triage state, but nothing consumed `open` — a finding could sit
unactioned forever (two were live at dispatch time).

- `scripts/mcp-fleet-findings.py` (new) — consumer in the
  parity-delta/timer-sentinel pattern. Reads `reports/mcp-fleet/meta.yml`
  `extra.findings` and acts only on `triage.state==open` findings with no
  `triage.card`:
  - severity >= `fleet_observation.finding_consumer.card_min_severity`
    (`warn`; the producer emits only info|warn — no `critical` exists) ->
    ONE backlog card via board-api `/card`, card id = finding id
    (`mcp-<host>-<kind>`, stable per host+kind). missing->create,
    done->reopen+comment (fresh meta IS the live check), open->comment only
    when the server set changed (per-finding signature in
    `~/var/chaba/mcp-fleet-findings.json` — no daily comment spam).
  - below floor -> ONE signature-deduped `/inbox` digest note
    (label `mcp-fleet-findings`), posted only when the set changes.
  - Boundaries kept: never writes `finding_triage` or card workflow fields
    it did not create; suppressed/carded never touched; meta older than 36h
    refused; pre-export meta (no `extra.findings`) refused.
- `scripts/mcp-inventory.py` — `--consolidate` now exports full finding
  objects into L2 `meta.yml` `extra.findings` (was `finding_ids` only).
- `docs/ssot/infrastructure/ssot.mcp.yml` — new
  `fleet_observation.finding_consumer` block (floor/digest/max-age + rationale).
- `docs/ssot/infrastructure/ssot.jobs.yml` — `mcp-fleet-report` gains third
  ExecStart `mcp-fleet-findings.py` + note documenting the consumer step.
- `systemd/generated/idc03/mcp-fleet-report.service` — regenerated (third
  ExecStart). Unrelated `RandomizedDelaySec` renderer drift on 109 other
  units was reverted to keep the diff clean.
- `docs/ssot/infrastructure/ssot.reports.yml` — mcp-fleet node purpose names
  the consumer.
- `tests/ops/test_mcp_fleet_findings.py` (new) — 16 unittest cases.
- `docs/ssot/jobs/mcp-tools/2026-12-08-fleet-findings-triage-loop.yml` — trail.

## Result / verification

- DONE WHEN met: seeded warn finding flowed detect -> real board-api card
  (`mcp-e2e-seeded-probe` -> OPS-2113); second run deduped
  (`exists-unchanged`, GET only); done->reopen path verified live; test card
  retired. Digest path covered by unit tests + dry-run (real `/inbox`
  deliberately not exercised to avoid a stray focus-inbox entry).
- Real open findings carded during verification and LEFT in backlog:
  `mcp-devin-lane-coverage` -> DEV-2114, `mcp-tony-omen-live-probe-fail` ->
  OPS-2115. Once merged+installed, the daily job finds them already carded.
- `python3 -m unittest discover -s tests/ops -p 'test_mcp_fleet_findings.py'`
  — 16 pass. `mcp-inventory.py --consolidate` smoke-run: `extra.findings`
  carries full objects incl. triage. YAML all parses.

## How to verify / follow-ups

- Merge -> repo-sync -> `render-jobs.py --host idc03 --install` so the third
  ExecStart lands before the next daily run.
- First scheduled run should show `exists-unchanged` for OPS-2115/DEV-2114.
- Edge noted in trail doc: retired auto-cards still GET as open — re-silencing
  a finding is the human-owned triage state's job (declared boundary).

lessons:
- board-api truncates card `brief` at 600 chars — keep auto-filed briefs
  under ~590 or the triage instruction lands mid-word.
- render-jobs.py regeneration drifts unrelated units (RandomizedDelaySec);
  checkout everything except the target job's files after regenerating.
- GET /card/<id> returns retired cards (column unchanged + `retired` field) —
  "missing" only means truly absent; consumers must not assume 404=never-existed.
- pytest is absent on dispatch hosts — write unittest-style tests
  (tests/ops/test_parity_delta.py pattern) so they run via `python3 -m unittest`.
