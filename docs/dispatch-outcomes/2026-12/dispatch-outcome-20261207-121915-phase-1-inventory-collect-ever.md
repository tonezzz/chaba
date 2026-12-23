# Dispatch outcome — host-local-job-scripts-converge (SYS-2046)

Card: `host-local-job-scripts-converge` — converge ssot.jobs exec lines that
point at unmanaged `~/.local/bin` scripts into the repo.

## What was found (Phase 1+2)

38 ssot.jobs exec/condition_path lines referenced `%h/.local/bin` or
`/home/tony/.local/bin` — 30 unique scripts across 6 hosts (idc03, idc02,
tony_dell, tony_omen, mn01, macbook). Full (job, host, script, size, mtime)
inventory is in the trail doc:
`docs/ssot/jobs/infrastructure/2026-12-07-host-local-job-scripts-converge.yml`.

Triage showed the card premise was partially stale:

- **15 unique scripts already ansible-managed** — byte-identical to
  `ansible/files/<host>/local-bin/` on every host (zero drift). These keep
  their `~/.local/bin` exec BY DESIGN: that path is the ansible install
  target, and the weekly `local-bin-census` + `audit-hosts` drift guard
  already cover them.
- **10 unique scripts already had canonical `scripts/` copies** — 8
  byte-identical on all job hosts; 2 (staleness-sentinel, tony-dell-mcp-health
  on tony_dell) had STALE local copies predating repo fixes — jobs were
  silently running old code.
- **5 truly unmanaged scripts** — the real converge targets.

## What changed (Phase 3, commit 17d0f441c2c on dispatch branch)

New repo files (all verified byte-identical to live, except one documented
path fix):

- `scripts/mddb/mddb-backup-offload.sh` (idc03, was unmanaged)
- `scripts/devin/devin-cleanup.py` (tony_dell + tony_omen identical copies;
  python content that wore a `.sh` name — renamed `.py`)
- `scripts/host/tony-dell/chaba-dell-health-agent.py`
- `scripts/host/tony-dell/cms-h3-publish.sh` (+ its unmanaged dependency
  `cms-h3-index.py`; internal call repointed to the repo path)
- `ansible/files/tony-omen/local-bin/open-jev-reclaim.sh` (was only inline
  `content: |` inside archived `open-jev-guard.yml` — extracted to the
  standard local-bin payload convention)

`docs/ssot/infrastructure/ssot.jobs.yml`: 22 exec/condition_path lines
repointed to `%h/CascadeProjects/chaba/scripts/...` repo paths (explicit
`/usr/bin/python3` or `/usr/bin/bash` prefix where the repo file is mode
100644; direct exec where 100755). `systemd/generated/` +
`docs/ssot/generated/jobs.*.yml` re-rendered — the render also absorbed
pre-existing manifest→generated drift (merge-sweep timeout, chaba-repo-sync,
never-rendered jobs), same pattern as prior dispatches.

## Phase 4 guard

Already implemented and verified — no new code needed:
`scripts/audit-hosts.py::_local_bin_drift` (daily audit lane) +
`scripts/ops/local-bin-census-report.py` `classify()`/`referenced_by()`
flag any `~/.local/bin` script that is referenced by a declared
unit/job but classifies `host-local`. Simulated against the post-change
repo: every remaining local-bin job reference classifies `ansible-files`;
moved scripts carry no local-bin refs so stale leftovers aren't flagged.

## Deploy note (important)

NOT deployed — dispatch rules. Post-merge per host:
merge → chaba-repo-sync (hourly) → `render-jobs.py --host <h> --ids <ids>
--install` (local-only; remote = ship script+manifest to /tmp then run over
ssh per KNOWN_PITFALLS). Live units keep exec'ing the still-present
`~/.local/bin` copies until install — zero breakage window. Stale local
copies of moved/repointed scripts should be deleted only AFTER the new
units are installed on every host.

Residual out-of-scope: `chaba-dell-health-agent.py` still calls
`~/.local/bin/mcp-debug` (symlink → `~/mcp-debug/mcp-debug.py`, not
job-referenced) — noted in the trail doc as a possible follow-up card.

## How to verify

- `python3 scripts/render-jobs.py --check` → OK 392 jobs
- `git show --stat 17d0f441c2c` — 41 files
- Trail doc has the full inventory table + per-script disposition.
- Card comms have the summary; board-api `/card/host-local-job-scripts-converge`.

lessons:
- Card premise was ~50% stale: always diff live ~/.local/bin copies against BOTH ansible/files/<host>/local-bin/ and scripts/ before treating scripts as unmanaged — most were already converged.
- `local-bin-census-report.py` classify() keys on INVENTORY hostnames (dashes: tony-dell), not ssot.jobs keys (underscores) — JOBS_KEY/FILES_DIR/AUDIT_KEY maps handle the translation.
- systemd/generated/ + docs/ssot/generated are committed render output; any ssot.jobs.yml edit must re-run render-jobs.py + render-jobs-catalog.py or gate.jobs-render fails — and the re-render absorbs unrelated pre-existing drift (expected, not a bug).
- Repo scripts at git mode 100644 need an explicit interpreter prefix in ssot.jobs exec (/usr/bin/python3, /usr/bin/bash); 100755 scripts exec the repo path directly.
- Never delete stale ~/.local/bin copies in the same change that repoints exec — installed units keep calling them until per-host render-jobs --install lands post-merge.
