# dispatch-outcome — converge-check-coverage-expansion (OPS-1731)

## What changed

Commit `6889140bb9c` on `dispatch/25691205-081644-converge-check-py-currently-ru` (not pushed).

**Surface audit (the card's "audit first" gate):**

| Candidate | Verdict |
|---|---|
| systemd drop-ins vs governance (OPS-1726) | Already covered — `systemd-governance.yml` ×7 hosts in CONVERGES, SSOT `ssot.systemd-governance.yml` |
| cron vs SSOT | No new pairs — only tony-omen codified (`tony-omen-services.yml`, already paired); tony-dell crontab explicitly "carded, not codified"; no other host declares cron |
| logrotate | Skipped — no declared desired-state, no render playbook |
| sysctl | Skipped — prose mentions in `ssot.security.idc0{1,2}.yml` only; nothing renders sysctl config |
| ~/.config/devin + ~/.local/bin (DEV-1728) | mcp-scripts already paired ×5; **added `deploy-runner-tools.yml` ×7 hosts** (~/.local/bin pinned tools vs `runner-tooling.manifest.json`) |

**New mechanism — `DIGEST_ONLY_PLAYBOOKS`:** deploy-runner-tools' copy
tasks are whitelisted-safe, but a real apply fires the
`restart runner-agent` handler which kills in-flight `devin-task-*`
dispatches — a side effect `--check --diff` output cannot show.
`classify_apply` and `consult_apply_safe` now reject playbooks in the
frozenset, so these pairs detect → card → consult-advise but never
auto-apply; repair stays on the guarded 2h `runner-tools-converge`
timer (which carries the busy-host check this loop lacks).

**Supporting changes:**
- `deploy-runner-tools.yml`: DRIFT-AUDIT verdict emission — `run_check`
  reports "error: no DRIFT-AUDIT verdict" on clean hosts without it.
- `fixture_row`: conditional `digest_only: true` flag (absent on normal
  rows → existing fixture fingerprints unchanged).
- `converge-drift-fixture-seed.py`: case `cd-13-runner-tools-digest-only`;
  `fixtures/converge-drift-tasks.jsonl` regenerated (13 rows).
- `ssot.jobs.yml`: ansible-converge-check note refreshed (was stale) +
  timeout 45m→60m for 32→39 pair growth; generated unit regenerated
  (needs `render-jobs.py --install` post-merge to take effect live).
- Trail doc: `docs/ssot/jobs/ops/2026-12-05-converge-coverage-expansion.yml`.

## Verification

- `pytest tests/ops/test_converge_check.py` — 44 pass (6 new
  DigestOnlySurfaceTests: pair registration, playbook-existence guard
  for the whole CONVERGES table, apply/consult-apply blocks, fixture flag).
- `pytest tests/devin/test_runner_tools_converge.py` — pass.
- `ansible-playbook --syntax-check` clean; live `--check --diff` on
  con01 + idc03 emits `DRIFT-AUDIT ... drift=no detail=in sync`;
  `run_check()` returns `status=clean` end-to-end.
- Drift=yes path: copy `changed` flags → `selectattr|map(item)|map(value)|map(dest)`
  chain verified against mock result structure.

## Known issues (not mine)

- `test_render_jobs.py::test_generated_tree_matches_manifest` fails on
  this branch AND is unrelated: 29 pre-existing generated-tree drift
  items (stale `ansible-*` units on tony_dell, missing
  `opencode-models-verify`/`mem-trend` units, idc02 audit-board diff).
  Someone merged ssot.jobs changes without regenerating
  `systemd/generated/`. Left untouched — likely another session's
  in-flight work.

## Lessons

- Playbooks without a DRIFT-AUDIT verdict line make converge-check
  report "error" on every clean host — any new CONVERGES playbook must
  emit one (copy the deploy-mcp-scripts pattern).
- `--check --diff` cannot see notified handlers: a whitelisted-module
  playbook can still have an unsafe apply (service restart). Whitelist
  per-task modules is necessary but not sufficient — check handlers.
- set_fact booleans from jinja `{{ }}` can arrive as truthy strings;
  compute `length > 0` / `changed` checks inside the consuming
  expression instead of storing the bool.
- ansible `dict2items` loop results nest as `result.item.value.<field>`
  — three map(attribute=...) hops to reach `dest`.
