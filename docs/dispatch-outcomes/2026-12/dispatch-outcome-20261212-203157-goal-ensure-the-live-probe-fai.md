# Dispatch outcome — mcp-tony-omen-live-probe-fail (OPS-2115)

## What was found

The live-probe-fail finding on tony_omen was already root-caused and fixed
earlier on 2026-12-12 by sibling sweep card OPS-2196
(`mcp-fleet-open-findings-omen-probe-fails-55fbd5`, merged a21161d8,
auto-verified 17:34) plus follow-ons OPS-2205/OPS-2206:

- omen external-DNS outage (OPS-2188) — recovered; remote-API servers
  (alphavantage, context7, docs-trade, github) probe OK again.
- google-home-lan + notebooklm — mn01 quadlets crash-looping ~5 days on
  conmon 2.1.13 rejecting `--log-tag` with k8s-file; fixed with
  `LogDriver=journald` overrides, then the landmine defused fleet-wide by
  removing `log_tag` from mn01 containers.conf (OPS-2206).
- colab-mcp — `generate-mcp-config.py` emitted a bare `run-colab-mcp.sh`
  name (rc=127 off-PATH); generator now emits absolute mcp-scripts paths
  and omen's live `mcp_config.json` was corrected.

Post-fix re-probe on tony_omen: **22/22 in-scope servers OK** (evidence in
`docs/ssot/jobs/infrastructure/2026-12-12-mcp-fleet-sweep-omen-dns-mn01-quadlets.yml`).

This card itself had ~15 failed dispatch attempts — all refused at profile
admission (`wrong_stage: job=S3 lane=S2; weak_verifier; quota_exceeded`)
because the auto-filed `lane_envelope` declared stage S3 on an S2
free_lane card. Routing was edited to `executor=devin` at 19:55, which is
how this run started.

## What changed

- Added `docs/ssot/jobs/mcp-tools/2026-12-12-tony-omen-live-probe-fail-close.yml`
  — the durable log/ack entry: resolution evidence, done-condition mapping,
  and the triage decision.
- Deliberately did **not** add a `fleet_observation.finding_triage` entry
  in `ssot.mcp.yml`: resolved findings are removed from that map
  (OPS-0035/36 convention — only live findings are triaged). Leaving the
  finding absent keeps the recurrence path alive: finding ids are stable
  per host+kind, so if live-probe-fail reappears the next mcp-fleet report
  re-opens this card via board-api instead of being silenced by a stale
  `carded`/`suppressed` record. Rationale documented in the job doc.
- Posted a close-out comment on the card via board-api.

## Result / done-condition

- Card marked done: handled by dispatcher/merge-sweep verified gate on this
  commit (branch `dispatch/20261212-203157-goal-ensure-the-live-probe-fai`).
- Log entry: the new job doc above.
- Fleet acknowledged: finding verified cleared; triage map clean per
  convention; next daily mcp-fleet-report should emit no
  `mcp-tony-omen-live-probe-fail` finding.

## How to verify

- `git show 3de6ca8` — the job doc commit.
- Card comms on `mcp-tony-omen-live-probe-fail` (board-api) — close-out entry.
- Next `reports/mcp-fleet/meta.yml` (idc03, daily job) should lack the
  `mcp-tony-omen-live-probe-fail` finding; if present, the consumer reopens
  the card automatically (card_state done -> reopen + comment).

lessons:
- lane_envelope stage/lane mismatch (S3 envelope staged on an S2 free_lane card) makes every opencode-profile claim fail profile admission — check stage vs lane before queueing auto-filed fleet cards; executor=devin needs no envelope.
- Resolved mcp-fleet findings do NOT get a finding_triage entry — the map is live-findings-only (OPS-0035/36); absent state preserves the done->reopen recurrence path.
- Auto-filed fleet-finding cards burn dispatch attempts on admission refusals for days before a human/agent edits routing — a card that fails admission repeatedly should have its lane_envelope removed or executor pinned early.
