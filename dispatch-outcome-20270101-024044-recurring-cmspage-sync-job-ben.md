# Dispatch Outcome: Recurring CMSPage Sync Job (`weaviate-cms-pages-sync`)

Promoted `scripts/weaviate/index-cms-pages.py` to a daily systemd user timer (`weaviate-cms-pages-sync.timer`) on `tony_omen` at `03:30:00` (after `weaviate-index` at `02:00:00`), following bench verdict (a).

## What Changed
- `docs/ssot/infrastructure/ssot.jobs.yml`: added `weaviate-cms-pages-sync` on `tony_omen` (`on_calendar: '*-*-* 03:30:00'`, `timeout: 1h`, `emit_run: true`, `~/venv-embeddings/bin/python /home/tony/CascadeProjects/chaba/scripts/weaviate/index-cms-pages.py --refresh-export --resume-from-weaviate --local-embed --batch-size 256`).
- `systemd/generated/tony_omen/weaviate-cms-pages-sync.{service,timer}`: rendered via `scripts/render-jobs.py --host tony_omen --ids weaviate-cms-pages-sync`.
- `docs/ssot/generated/jobs.*.yml`: regenerated via `scripts/render-jobs-catalog.py`.
- `docs/ssot/jobs/mddb/2027-01-01-weaviate-cms-pages-sync.yml`: documented schedule, `chonkie==1.7.0` + `sentence-transformers` venv requirement, dual-store boundary rule, and accepted known gaps (upsert-only, 10k GraphQL pagination cap, stale tail chunks).

## Verification
- `~/venv-embeddings/bin/python -c "import chonkie, sentence_transformers; print('chonkie:', chonkie.__version__)"` -> `chonkie: 1.7.0`.
- Installed `weaviate-cms-pages-sync.{service,timer}` to `~/.config/systemd/user/` on `tony-omen`, ran `systemctl --user daemon-reload && systemctl --user enable --now weaviate-cms-pages-sync.timer`.
- `systemctl --user is-active weaviate-cms-pages-sync.timer` -> `active`.
- `python3 scripts/ops/jobs-render-drift.py --hosts tony_omen --json` -> no drift for `weaviate-cms-pages-sync`.
- First service run: not yet fired (scheduled for `03:30:00`; current time `02:41`).

```yaml
spec_coverage:
  - item: "Add ssot.jobs.yml entry (weaviate-cms-pages-sync) on tony_omen at 03:30 daily"
    status: done
    note: "Added to docs/ssot/infrastructure/ssot.jobs.yml and rendered jobs catalog"
  - item: "Render systemd units and verify jobs-render-drift.py clean"
    status: done
    note: "Rendered systemd/generated/tony_omen/weaviate-cms-pages-sync.{service,timer}; jobs-render-drift.py clean"
  - item: "Write job doc under docs/ssot/jobs/ documenting known gaps and boundary rule"
    status: done
    note: "Written to docs/ssot/jobs/mddb/2027-01-01-weaviate-cms-pages-sync.yml"
  - item: "Install and activate systemd timer on tony_omen"
    status: done
    note: "Installed to ~/.config/systemd/user/ and enabled --now; is-active=active; first run scheduled at 03:30:00"

lessons: []
```
