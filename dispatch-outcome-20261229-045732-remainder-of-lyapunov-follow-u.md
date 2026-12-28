# Dispatch outcome — lyapunov-follow-up-volatility-preserving-5245b1-spec-gap (gen-1)

## What was found

Verify-only close. Both uncovered spec items were already delivered by the
parent card's gen-3 dispatch `25691228-062006` (tony-dell, merged to chaba
master 2026-12-28, outcome doc
`dispatch-outcome-25691228-062006-goal-implement-a-volatility-pr.md`), which
the parent card's comms explicitly delegated to this card ("verify
idc02:~/CascadeProjects/trading-research git log — likely already done; do
not re-implement"). Parent card `lyapunov-follow-up-volatility-preserving-5245b1`
is `done` (merge-sweep auto-closed 2026-12-28 06:43).

## Verification this run (independent, over ssh from mn01 → idc02)

- `idc02:~/CascadeProjects/trading-research` exec checkout exists, branch
  `main`, clean `git status`; log shows `e8ece21` (regenerated study reports)
  on top of `cdbb06c` (seed from chaba `a32bfb64e79`).
- Bare origin `idc02:~/CascadeProjects/trading-research.git` exists,
  `HEAD -> refs/heads/main`, same two commits.
- Contents confirmed: `research/lyapunov_{screen,vol_surrogate}.py`,
  `reports/edge-exhaust/` incl. `lyapunov-vol-surrogate-validation.json`.
- Re-ran the numerical verification on the designated host:
  `.venv/bin/python research/lyapunov_vol_surrogate.py --selftest --out
  reports/edge-exhaust` → **selftest PASSED 9/9**; regenerated validation
  JSON byte-identical (tree clean afterward).

## Files changed in this worktree

- `dispatch-outcome-20261229-045732-remainder-of-lyapunov-follow-u.md` (this doc)
- `docs/ssot/jobs/infrastructure/2026-12-29-trading-research-repo-idc02.yml`
  — durable trail for the new repo (layout, commits, verification,
  registration state, residual pointer to SYS-3441)

No chaba source changes — deliverables live in the trading-research repo on
idc02 (outside this worktree by design).

## Residual (owned elsewhere, not this card's spec)

Canonical chaba-side dispatch registration (`scripts/devin/dispatch-repos.conf`,
`dispatch_repos.py` BUILTIN_REPOS/REPO_META, `ssot.repos.yml`, REPO_TESTS
merge gate, fleet conf sync) + GitHub-remote/backup decision → **SYS-3441
`trading-research-repo-create`** (backlog). Host-local `repos.conf` on idc02
already registers `repo=trading-research` (gen-3).

## How to verify

```sh
ssh idc02 'cd ~/CascadeProjects/trading-research && git log --oneline -3'
# e8ece21 reports: regenerate lyapunov-vol-surrogate study on idc02 (full screen, jobs=4)
# cdbb06c seed: lyapunov surrogate-null research from chaba a32bfb64e79
ssh idc02 'cd ~/CascadeProjects/trading-research && .venv/bin/python \
  research/lyapunov_vol_surrogate.py --selftest'
# selftest PASSED — 9/9
```

## spec_coverage

```yaml
spec_coverage:
  - item: "Hosted in the dedicated trading/research repository per owner instruction; Host/Repo idc02 / trading-research — verify exact host and repo availability"
    status: done
    note: "Delegated to gen-3 dispatch 25691228-062006; independently re-verified this run: bare ~/CascadeProjects/trading-research.git + exec checkout ~/CascadeProjects/trading-research on idc02, branch main @ e8ece21, clean tree."
  - item: "Done-condition: tested surrogate generation script and validation report committed to the designated repository and pass numerical verification tests"
    status: done
    note: "research/lyapunov_vol_surrogate.py + reports/edge-exhaust/lyapunov-vol-surrogate-validation.json committed on idc02 trading-research main (cdbb06c, e8ece21); --selftest re-run this session: 9/9 PASS, byte-identical validation JSON."
```

lessons:
  - "Spec-gap remainder fully covered by a later parent-card dispatch resolves as done-with-delegation-note + independent re-verification — do NOT re-implement (auto-cards a duplicate every sweep)."
  - "idc02 ssh works from mn01 dispatch sessions (BatchMode); `git --git-dir=~/path` does NOT expand ~ — use \$HOME or an absolute path."
  - "Selftest writes its validation JSON into --out; on the seeded repo it regenerates byte-identical output, so git status stays clean — safe to re-run as verification."
