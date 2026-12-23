# Dispatch outcome — chaba-memory-fleet-status-section (MEM-2011)

## What changed

Added a bounded `fleet-status` section to the **devin** profile of
`docs/ssot/chaba/ssot.chaba.memory.yml` (priority 50, soft 2400 /
hard 3200 chars ≈ 600 tokens, `hide_empty: true`, rolling-log source
`~/.local/share/chaba/fleet-status.md`, `max_entries: 2`,
`entry_match: "^## Fleet status"`, `entry_max_chars: 3600`), placed
between `sessions` and `focus` in `sections` + `overflow_order`.
Guest profile untouched.

New producer `scripts/chaba/fleet-status.py` renders one
`## Fleet status` entry from **latest-known-good state files only**
(never live probes):

- `job-health-sweep.json` on con01/idc02/idc03/mn01/tony_dell —
  failing-verdict counts fleet-wide + worst 5 by consec failures
- `config-drift-audit.json` + newest `nesttools-audit/*/summary.yml`
  (tony_dell local)
- mcp-fleet `meta.yml` + `MCP-FLEET-REPORT.md` findings (idc03 local)

Remote reads via `scripts/lib/ssh_route.py`; missing/unreachable
sources degrade to one-line notes; exit 1 only when every source
group is dark.

Job `chaba-fleet-status` declared in `ssot.jobs.yml` on the three
`chaba-render-memory` hosts (tony_dell, tony_omen, idc03) —
`*-*-* 07:35:00`, persistent, 10m timeout. Rendered units committed
under `systemd/generated/{tony_dell,tony_omen,idc03}/`; the three
`docs/ssot/generated/jobs.*.yml` catalog entries were hand-inserted
at sorted position and diff-verified byte-identical against
`render-jobs-catalog.py --out` output (full regen would have pulled
unrelated upstream manifest drift). Trail doc:
`docs/ssot/jobs/context-retrieval/2026-12-07-fleet-status-memory-section.yml`.

Commit `0fb4a889dd6` on `dispatch/20261207-112507-gap-found-tracing-ansible-find`.

## Result / how to verify

- `python3 scripts/chaba/fleet-status.py` on con01 → wrote
  `~/.local/share/chaba/fleet-status.md` (1723 chars, all 4 source
  groups live: ~50 failing job verdicts, 7 drift pairs, mcp-fleet
  delta/2 findings, nesttools summary).
- `python3 scripts/chaba/render-memory.py --config <tmp-with-render.dir>`
  → devin `context.md` contains `## fleet-status` with the live
  snapshot (1724 chars, untruncated); `context-guest.md` has zero
  matches.
- `python3 scripts/render-jobs.py --check` → OK 388 jobs, 8 hosts.
- `python3 scripts/chaba/render-memory.py --check` → clean.

## Follow-ups (post-merge, not dispatch scope)

- Install units: `render-jobs.py --host {tony_dell,tony_omen,idc03}
  --ids chaba-fleet-status --install`, then seed
  `fleet-status.md` on those hosts (or let the first 07:35 timer
  fire) so the section populates before the next render sweep.
- Until then `hide_empty` keeps the section out of context.md.

lessons:
- A broad `git checkout -- .` cleanup loop reverted ALL prior edits and deleted the untracked producer script — after any broad revert, re-verify every touched file before continuing.
- `docs/ssot/generated/jobs.*.yml` can be hand-patched at sorted position and verified with `render-jobs-catalog.py --out <tmpdir>`; the in-place regen rewrites every host file and pulls unrelated manifest drift.
- render-memory.py accepts `--config <path>` with `render.dir` overridden — a clean way to test-render context.md without touching live memory dirs.
- `scripts/lib/ssh_route.py` (direct tailnet first, ssh-config fallback) is the established pattern for cross-host state reads in producer scripts.
