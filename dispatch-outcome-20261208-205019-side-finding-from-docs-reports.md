# Dispatch outcome — nesttools-registry-drift-202612 (2026-12-08)

Side-finding from `docs/reports/nesttools-write-door-audit-2026-12-06.md`
(SEC-1901): the canonical tool registry `docs/ssot/infrastructure/ssot.tools.yml`
had drifted from the live ada-voice tool surface. Re-inventoried against the
idc03 canonical checkout (`~/CascadeProjects/ada-voice`, 37 live tools.d
manifest entries) and remediated.

## What changed

- **`docs/ssot/infrastructure/ssot.tools.yml`**
  - New `vocab.mutates` — marks read-tier rows whose surface mutates via
    arg/action-scoped writes. Chosen over relabeling to `mixed` because
    `mixed` is already the provider/conditional-gate tier and `policy` must
    stay tools.d-manifest vocabulary (the generator emits it verbatim).
  - `mutates: true` on 23 read-policy rows — the card's 14 plus same-class
    finds (board.inbox, speaker.profiles, media.adobe_stock_qc,
    media.render_video, comms.conv_journal, device.gesture_controls,
    agent.resolve_action, dev.read, device.printer).
  - New `status: staged` rows `cms.wp_read` (policy read) and
    `cms.wp_update` (policy confirmed) — staged drops in
    `integrations/ada-voice`, verified NOT live on idc03/tony-omen/idc02.
    Every other catalog "missing" name already had a row under its
    canonical name.
  - Inventory counts updated: 132 rows, 37 live + 4 staged tools.d drops.
- **`scripts/gen-tool-surfaces.py`** — carries `mutates` into
  realtime_provider decl stubs, ada-ocb `ada-control.tools.json`, and a
  `# mutates: true` comment in the generated manifest (kept out of the
  spec dict so `_manifest_spec_equal` never compares it — the live
  manifest has no such key).
- **`docs/ssot/generated/tool-surfaces/`** — regenerated for tony_omen +
  tony_dell. `--check` = 0 failures both hosts; WARNs are the 4 staged
  drops (asset_save, kk_places, wp_read, wp_update). Side-fix: committed
  `mcpServers.tony_omen.json` had pre-existing artifact drift, now
  converged.
- **Drift gate wired (phase-4 tail)** — new `ssot.jobs.yml` job
  `tool-surfaces-drift-check` (idc03, weekly Sun 06:15, persistent,
  `on_failure: ada-report-fail`) running `--check` per committed
  devin-lane host; rendered units committed under
  `systemd/generated/idc03/`. Declare-only: install via
  `render-jobs.py --host idc03 --install` after merge. Phase-3 job doc's
  `remaining_phase4` updated.
- **Trail** — `docs/ssot/jobs/mcp-tools/2026-12-08-nesttools-registry-drift.yml`.

## How to verify

```
python3 scripts/gen-tool-surfaces.py --check --host tony_omen   # 0 failures
python3 scripts/gen-tool-surfaces.py --check --host tony_dell   # 0 failures
python3 scripts/render-jobs.py --host idc03 --ids tool-surfaces-drift-check
python3 -c "import yaml; yaml.safe_load(open('docs/ssot/infrastructure/ssot.tools.yml'))"
```

Card comms posted with the same summary. No commits made (dispatch
worktree; merge-sweep picks up the diff).

lessons:
- ssot.tools.yml row `notes:`/`coverage:` plain scalars break on any `: `
  inside the text — three separate YAML scanner errors this session
  (`live surface:`, `card-id): every`, list items starting `mutates:`).
  Prefer `>-` folded scalars or rephrase to ` — `.
- The catalog's "missing" tool names are surface names, not canonical
  row names — always map through `surfaces:` (the four cms.* WP writers
  all surface as `wp`); only wp_read/wp_update were real gaps, and both
  are staged drops never deployed.
- `status: staged` rows flow into generated artifacts and surface as
  `declared_not_live` WARNs in `--check` — the right severity for
  declared-but-undeployed drops (asset_save/kk_places precedent).
- `--check` freshness is per `--host`: committed per-host artifacts
  (mcpServers.<host>.json, mcp-wrappers.expected.<host>.yml) need one
  check run per host or half the artifact set goes unverified.
- ssh idc03->idc03 works (verified) — the drift job's default
  `--ada-voice-host idc03` self-read is safe on-host; no
  `--ada-voice-repo` override needed.
