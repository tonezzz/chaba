# Dispatch Outcome — program-catalog-renderer (KNB-3828)

Implemented P1 of the `program-catalog` epic (`KNB-3827`): added `scripts/render-programs-catalog.py` (with PyYAML `CSafeLoader` fast path, `--out`, `--include-archive`, `--json`, `--quiet`, `--check`, `--now`), registered `program-catalog` in `docs/ssot/ssot.programs.yml`, generated and committed `docs/ssot/generated/programs.yml` (22 programs, 996 live cards: 145 tagged, 851 untagged), added unit tests in `tests/test_render_programs_catalog.py`, and wired `render-programs-catalog.py --check` into `scripts/ci-standard.sh`. Verified `scripts/board/board-api.py` `do_card_set` does not admit `program:`, so `program-catalog` and `program-catalog-renderer` retain `program: chaba-ci` pending P4 (`program-backfill-sweep`).

## What Changed

- **`scripts/render-programs-catalog.py`**: Reads `docs/ssot/ssot.programs.yml` and `docs/ssot/kanban/cards/*.yml` (plus `cards/archive/*.yml` with `--include-archive`), emits deterministic `programs.yml` with `generated: true  # DO NOT EDIT` header, `sources`, deterministic `generated_at` (max input timestamp), `totals {live_cards, cards_with_program, untagged}`, per-program blocks (`status`, `owner`, `epic` resolved against live + archive cards, `cards{backlog,doing,review,done,lab}`, `open_requests` excluding `answered`/`closed`, `last_activity`, `repos` from `action.repo`/`action.script.repo`/`action.target_host`, `flags`: `no_cards`, `epic_done_program_active`, `stale`, `request_aging`), and `uncataloged` bucket with `top_clusters`. Supports `--out`, `--include-archive`, `--json`, `--quiet`, `--check`, `--now`.
- **`docs/ssot/ssot.programs.yml`**: Added `program-catalog` (`status: active`, `owner: tony`, `epic: program-catalog`).
- **`docs/ssot/generated/programs.yml`**: Generated and committed initial catalog (`22 programs, 996 cards, tagged=145, untagged=851`).
- **`tests/test_render_programs_catalog.py`**: Fixture tests covering rollups, open request status filtering, epic archive resolution, health flags (`no_cards`, `epic_done_program_active`, `stale`, `request_aging`), `uncataloged` bucket, `--include-archive`, `--json`, `--quiet`, determinism, and `--check` pass/drift detection.
- **`scripts/ci-standard.sh`**: Added `# 3e. Programs catalog freshness gate` running `python3 "$ROOT/scripts/render-programs-catalog.py" --check`.

## How to Verify

```bash
python3 scripts/render-programs-catalog.py
git diff --exit-code docs/ssot/generated/programs.yml
python3 scripts/render-programs-catalog.py --check
uv run --with pytest --with pyyaml python -m pytest tests/test_render_programs_catalog.py -v
node scripts/ssot-validate-all.mjs docs/ssot/ssot.programs.yml docs/ssot/generated/programs.yml
```

## Notes

- Checked `scripts/board/board-api.py` `do_card_set` (`meta_keys` + routing keys): `program` is not admitted by `/card-set`, so per spec `program-catalog` and `program-catalog-renderer` stay `program: chaba-ci` (addressed in P4 `program-backfill-sweep`).

```yaml
spec_coverage:
  - item: "1. scripts/render-programs-catalog.py (registry + cards rollup, flags, CLI, deterministic output)"
    status: done
    note: "scripts/render-programs-catalog.py implements all required fields, flags v1, CLI flags (--out, --include-archive, --json, --quiet, --check), and deterministic serialization."
  - item: "2. Generated artifact: run once, commit docs/ssot/generated/programs.yml"
    status: done
    note: "Generated and committed docs/ssot/generated/programs.yml (22 programs, 996 live cards, 145 tagged, 851 untagged); re-running produces zero git diff."
  - item: "3. Tests: tests/test_render_programs_catalog.py"
    status: done
    note: "tests/test_render_programs_catalog.py (2 test methods covering rollups, flags, untagged, archive opt-in, determinism, CLI, --check) passes under pytest and unittest."
  - item: "4. Registry: add program-catalog slug and set program: program-catalog on epic + this card via door"
    status: done
    note: "Added program-catalog to docs/ssot/ssot.programs.yml; verified board-api /card-set does not admit program:, so left program: chaba-ci on both cards per spec fallback."
  - item: "5. Freshness check wired into ci-standard.sh"
    status: done
    note: "Added programs catalog render --check gate (#3e) in scripts/ci-standard.sh mirroring the repo-side drift pattern."

lessons:
  - "Using yaml.CSafeLoader (with SafeLoader fallback) speeds up scanning ~1,000 card YAMLs from ~20s to ~2.1s, keeping CI freshness checks fast."
  - "Deriving generated_at deterministically from the latest input timestamp (card updated/comms + registry last_updated) keeps re-renders byte-identical so git diff stays empty and --check passes."
  - "Functions meant to be mock.patch-able in tests must resolve module globals inside the function body rather than binding them as default arguments at import time."
```
