# Dispatch outcome — nesttools-checkout-drift (20261207-162839)

Card: `nesttools-checkout-drift` (ref OPS-2003, finding AUD-1944 #1).
Spec: reconcile ada-voice checkout drift fleet-wide (tools.d modules
20–41/host, ada_mcp.py 26–30 tools), pin OPS-1891 generators to the
canonical idc03 checkout. Done = drift table + fix or documented
exception per host.

## What changed (chaba worktree, branch dispatch/20261207-162839-…)

- `scripts/gen-tool-surfaces.py`
  - `--check` drift gate now pins the canonical ada-voice checkout:
    new `--ada-voice-host <ssh-host>` reads the four live surfaces
    (`backend/tools.d/manifest.yml`, `backend/realtime_provider.py`,
    `opencode/opencode.json`, `opencode/ada_mcp.py`) over BatchMode ssh;
    **default for `--check` is idc03** (production checkout). The
    runner's own `~/CascadeProjects/ada-voice` is never assumed
    canonical — fleet clones drifted 20–41 modules.
    `--ada-voice-repo` still forces a local checkout; `--opencode-json`
    / `--ada-mcp` remain explicit overrides.
  - Added `--surface {all,ada-voice,ada-ocb,devin}` and `--outdir`
    alias so the declared ansible `generator_args`
    (`--surface ada-voice --host {host} --outdir {outdir}`) actually
    parse — previously those flags did not exist.
- `ansible/playbooks/vars/nesttools-surfaces.yml` — updated the
  OPS-1891 caveat: generator landed, args now parse; remaining gaps
  before flipping `kind: generated` live are the fragment→manifest
  merge mechanic and the git-checkout dest (owner decision).
- `docs/ssot/jobs/mcp-tools/2026-12-07-nesttools-checkout-drift.yml` —
  full drift table (before/after per host), per-host verdicts, findings
  F1–F3, verification commands.

## Fleet reconcile (live, via ssh — no deploys, ff-only pulls)

| host | role | tools.d before→after | ada_mcp before→after | action |
|---|---|---|---|---|
| con01 | exec clone | 20→41 | 0→30 | ff-pulled to c6bb041; 3 stale dirty files restored (all superseded by upstream; patch snapshot /tmp/ada-voice-drift-snapshot-20261207/) |
| tony-macbook | exec clone | 20→41 | 0→30 | ff-pulled to c6bb041 (untracked-only dirt left) |
| tony-omen | dev :8005 | 40→41 | 30→30 | fetch + ff-pull to c6bb041 |
| idc02 | staging | 41→41 | 30→30 | ff-pulled to c6bb041; dirty tracked files were redundant (==origin/main or ==pushed fix/ada-1756 branch) |
| mn01 | standby | 41→41 | 30→30 | already clean at c6bb041 (ada-standby-sync) |
| idc03 | production | 41→41 | 30→30 | documented exception — deploy-ada.sh owns; 3 behind its pull source by design |
| tony-dell | edit point | 32→32 | 26→26 | documented exception — checkout parked on ada-consult-pr12-edit (+5 unpushed, ~900 lines WIP); carded follow-up |

Truth anchor: GitHub `origin/main` = c6bb041. All exec/staging/dev
clones now sit there with 41 tools.d modules / 30 ada_mcp tools.

## Findings (in job doc)

- **F1 (carded):** tony-dell local `main` diverged from GitHub
  (+1 unpushed merge 9b5d44c, −4 commits). idc03 pulls from
  `ssh://tony-dell/...` — the production deploy feed is the diverged
  local main, not GitHub. Follow-up card filed via board-api.
- **F2:** only mn01 has a recurring ada-voice ff-sync job; exec clones
  drifted 3–7 weeks silently until this audit.
- **F3:** the audit probe counts whatever branch is checked out —
  per-host numbers are checkout-state, not release-state.

## Verification

- `python3 scripts/gen-tool-surfaces.py --check` (run on con01, pinned
  to idc03 over ssh): **0 failures**, 3 warnings (asset_save +
  kk_places declared_not_live — staged drops by design; no --mcp-config
  passed). Same verdicts via `--ada-voice-repo` on the now-current
  con01 checkout.
- `--surface ada-voice --outdir /tmp/x` emits exactly the 2 lane
  artifacts; committed `docs/ssot/generated/tool-surfaces/` still
  equals fresh generation.
- Post-pull probes on all 7 hosts confirm the table above.

lessons:
- `git pull --ff-only` refuses on ANY dirty file upstream also touched —
  check `comm -12 <(git status --porcelain|awk '{print $2}') <(git
  diff --name-only HEAD...origin/main)` first; worktree==origin/main
  content can be safely `git checkout HEAD --`'d before pulling.
- Uncommitted checkout dirt is often redundant: verify against BOTH
  origin/main AND pushed branches (`git diff origin/<branch> -- file`)
  before treating it as work worth keeping.
- idc03 ada-voice `origin` is `ssh://tony-dell/...` (the edit point's
  repo), not GitHub — "behind origin/main" on idc03 measures the
  tony-dell local main, which itself can diverge from GitHub.
- Plain-scalar YAML job docs break on `word: ` inside multi-line values
  — use `>-` folded blocks for prose fields.
- gen-tool-surfaces.py `--check` now defaults to `--ada-voice-host
  idc03`; pass `--ada-voice-repo` explicitly when auditing a specific
  clone.
