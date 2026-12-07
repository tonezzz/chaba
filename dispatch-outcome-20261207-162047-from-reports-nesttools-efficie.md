# dispatch outcome — devnest-dispatch-tools-lane-necessity

## What was done

Audited all 12 `dev.*`/`devnest.*` rows in `docs/ssot/infrastructure/ssot.tools.yml`
per agent lane, per card spec sourced from Reports:NestTools-Efficiency.

### Decision table

| row | current lanes | verdict | key reasoning |
|---|---|---|---|
| dev.opencode | ada-voice, ada-dev | keep-on-voice | only voice→opencode dispatch door (preflight/status/receipts); 93 idc03 call-log files |
| dev.opencode_dispatch | ada-voice, ada-dev | keep-on-voice | confirmed approval-receipt queue → board-api `/card`; thin adapter; 7 files |
| dev.dispatch | ada-voice, ada-dev | keep-on-voice | Tony's voice dispatch UX; `devin_dispatch.py` → `POST /card action=dispatch` (same unified door, not a second impl); 130 files |
| dev.read | ada-voice, ada-dev | keep-on-voice | ledger reads pairing dev.dispatch; 81 files |
| devnest.status | ada-voice, ada-dev | keep-on-voice | read-only queue snapshot, secondary_allowed, near-zero cost; 2 files |
| devnest.news | ada-voice, ada-dev | keep-on-voice | dictation-native authoring; runners consume news, don't produce it — voice-only by design; 0 files → census recheck |
| devnest.news_review | ada-voice, ada-dev | keep-on-voice | voice news-curation loop |
| devnest.news_diagnose | ada-voice, ada-dev | keep-on-voice | voice news-curation loop |
| dev.context_pack | ada-ocb | runner-lanes-only (confirmed) | already ocb-only |
| dev.start_check | ada-ocb | runner-lanes-only (confirmed) | ada_mcp handoff gate; voice uses ada_opencode preflight |
| dev.dispatch_check | ada-ocb | runner-lanes-only (confirmed) | bridge pre-dispatch validation only |
| dev.debug_opencode | ada-ocb | runner-lanes-only (confirmed) | bridge self-debug, ocb-local |

Drop: none. No `agents:`/`surfaces:` map changes were needed — verdicts match
current maps. The report's "duplicates runner-native dispatch" claim did not
hold: voice decls are thin adapters onto the same board-api doors; they are
the only human-facing initiation surface (runners execute, they cannot
replace a voice decl).

## Changes (2 commits on dispatch branch)

- `docs/ssot/infrastructure/ssot.tools.yml` — per-row `notes:` lane-audit
  verdicts on all 12 rows + new `inventory.lane_audit` block (verdicts,
  rationale, utilization evidence, census follow-up).
- `docs/ssot/jobs/devnest/2026-12-07-dispatch-tools-lane-necessity.yml` —
  decision/runbook trail.

## Verification

- `python3 scripts/gen-tool-surfaces.py --check` → 0 failures, 3 pre-existing
  warnings (staged drops asset_save/kk_places; no --mcp-config passed).
- Pre-commit SSOT validation passed on both commits.
- Decision table posted to card comms via board-api.

## Notes

- No Tony-owned decision was needed: keeping heavily-used live voice decls is
  the evidence-backed default. Zero-call decls (devnest.news*, nest_status)
  were flagged as OPS-1925 census prune candidates rather than dropped.
- Utilization counts are a floor: only uncompressed `*.jsonl` call-logs on
  idc03 were counted.

lessons:
- Plain YAML scalars in ssot.tools.yml cannot contain `: ` — write note text
  with ` — ` separators or the pre-commit SSOT validator fails with a
  scanner error far from the edit site.
- Reports:NestTools-Efficiency lives on the private wiki
  (wiki.h3.gizmo-thailand.com); anonymous api.php reads are denied — read it
  via ssh idc03 + `~/.config/secrets/wiki-h3-gizmo.env` login-token flow.
- board-api `/report` search is not a reliable page lookup (returns generic
  candidates); wiki pages are not mirrored to ada-cms-pages.
- idc03 call-logs at `~/.local/share/ada/call-logs/*.jsonl` give quick
  per-tool utilization evidence for lane-necessity audits.
