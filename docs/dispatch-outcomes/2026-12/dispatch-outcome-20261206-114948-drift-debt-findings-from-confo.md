# dispatch-outcome — conformance-ocb-playbook-registry-gap

Card: `conformance-ocb-playbook-registry-gap` (OPS-1776). All three
conformance findings on the ada-ocb playbook family are resolved in this
worktree (branch `dispatch/20261206-114948-drift-debt-findings-from-confo`).

## What changed

1. **Registry gap closed** — `docs/ssot/infrastructure/ssot.ansible-change-procedure.yml`:
   `playbook_registry` now lists all six ocb-family playbooks
   (`ada-ocb-preflight/plan/audit/verify/upgrade.yml` +
   `converge-ocb-services.yml`) with one-line descriptions, plus a comment
   declaring the registry curated (notable/gated), not exhaustive, and
   pointing at `playbooks/{tasks,templates,vars}/` for companions.

2. **Dead fact removed** — `ansible/playbooks/ada-ocb-preflight.yml`: deleted
   the `Resolve SSOT contract source` task that set `ocb_ssot_raw` and never
   consumed it. `ocb_ssot_raw` now exists only in
   `tasks/ada-ocb-assert.yml`, where it is set and used (grep-verified).

3. **Report-builder dedup** — the ~65-line `benchmark_host_report` Jinja
   block that was copy-pasted between `ada-ocb-preflight.yml` and
   `ada-ocb-verify.yml` (and drifted: verify had an extra `edge_http` row)
   is now `ansible/playbooks/tasks/ada-ocb-benchmark-report.yml`, included
   by both playbooks. Verify passes `ocb_report_include_edge_check: true`
   to keep its extra consumer check; preflight output is unchanged. The
   task file's header cross-references `tasks/ada-ocb-assert.yml` so the
   contract field list has one place to update. Full dedup against the
   assert gate itself was deliberately not done — assert is a hard gate,
   the report builder is non-fatal evidence; noted in the jobs trail.

Trail doc: `docs/ssot/jobs/ops/2026-12-06-ocb-playbook-registry-debt.yml`.

## Verification

- `ansible-playbook --syntax-check` clean on preflight, verify, plan.
- All touched YAML parses (`yaml.safe_load`).
- Render-verified the extracted task file end-to-end with a throwaway
  inventory (fakepane with seeded `ocb_probe` facts + ghostpane with no
  probe): edge-check mode emits 9 checks incl. `edge_http`, default mode 8,
  unreachable branch produces the same `unreachable` report shape as
  before. Test playbook deleted afterwards; no live hosts were touched.

## Notes / incidents

- Mid-task I typo'd a path and wrote the jobs trail file into a stale
  empty sibling directory `dispatch-wt-20261006-...` (not a registered
  worktree, not this session's). I moved the file here and removed the
  empty husk with `rmdir -p`; `git worktree list` confirms nothing
  registered was affected.

lessons:
- ansible `include_tasks` inside a file under playbooks/tasks/ resolves
  sibling includes relative to that tasks dir — use bare filename, not
  `tasks/<name>.yml`.
- Templar(variables=...).template() does NOT render bare strings in this
  ansible version — verify Jinja refactors with a throwaway playbook +
  fake local host instead.
- Dispatch worktree names differ by date digits (20261006 vs 20261206) —
  sibling dirs exist; always pwd before writing absolute paths.
