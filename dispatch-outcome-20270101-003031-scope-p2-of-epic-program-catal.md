# Dispatch Outcome — program-catalog-surfaces (P2 of epic program-catalog / KNB-3827)

## What changed
- **board-api `GET /programs`** (`scripts/board/board-api.py`):
  - Added `PROGRAMS_YML = REPO / "docs/ssot/generated/programs.yml"` and `programs_view(q)` reading the file fresh per request.
  - Supports full rollup JSON (default), `?program=<slug>` drill-down, `?compact=1` summary projection, and `?format=yaml` raw YAML response.
  - Wired `GET /programs` in `do_GET` and documented it in the module docstring.
- **Regeneration job** (`docs/ssot/infrastructure/ssot.jobs.yml`, `systemd/generated/idc03/programs-catalog-regen.{service,timer}`, `docs/ssot/generated/jobs.idc03.yml`):
  - Added `programs-catalog-regen` on `idc03` (`hourly`, `cwd: %h/CascadeProjects/chaba-tony-dell`, `exec: /usr/bin/python3 %h/CascadeProjects/chaba-tony-dell/scripts/render-programs-catalog.py`).
  - Rendered systemd units via `scripts/render-jobs.py --host idc03` and updated `docs/ssot/generated/jobs.idc03.yml` via `scripts/render-jobs-catalog.py`.
- **Scheduled drift gate** (`scripts/ops/ansible-audit-board.sh`):
  - Added Phase-3 `programs-catalog-drift` running `scripts/render-programs-catalog.py --check` in the daily `ansible-audit-board` lane on `idc02`.

## Verification
- `programs_view` in `scripts/board/board-api.py` verified via Python smoke test for default rollup, `?program=chaba-ci`, `?compact=1`, `?format=yaml`, and unknown program 404 handling.
- `python3 scripts/render-programs-catalog.py --check` verified exiting 1 on stale `docs/ssot/generated/programs.yml` drift.
- `scripts/render-jobs.py --host idc03` and `scripts/render-jobs-catalog.py` exited 0 and generated `systemd/generated/idc03/programs-catalog-regen.{service,timer}` and `docs/ssot/generated/jobs.idc03.yml`.

spec_coverage:
  - item: "board-api GET /programs (full rollup, ?program=<slug>, ?format=yaml, ?compact=1)"
    status: done
    note: "Implemented in scripts/board/board-api.py and verified locally via programs_view smoke test"
  - item: "Regeneration job in ssot.jobs.yml + rendered systemd units"
    status: done
    note: "Added programs-catalog-regen in ssot.jobs.yml; rendered systemd/generated/idc03/programs-catalog-regen.{service,timer} and jobs.idc03.yml"
  - item: "Scheduled drift gate"
    status: done
    note: "Added render-programs-catalog.py --check to scripts/ops/ansible-audit-board.sh (daily idc02 lane)"
  - item: "Live verification on idc03:10000 and programs-catalog-regen.timer active on idc03"
    status: not-done
    note: "Isolated dispatch worktree; requires merge + deploy/converge on idc03 before live endpoint and timer can be verified"

lessons:
  - "render-jobs-catalog.py must be re-run after any ssot.jobs.yml edit so docs/ssot/generated/jobs.<host>.yml stays in sync."
