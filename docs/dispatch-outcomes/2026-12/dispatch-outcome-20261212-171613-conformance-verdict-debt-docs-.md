# Dispatch outcome — conformance verdict debt: deploy-mcp-verify-script.yml

Card: deploy-mcp-verify-script-yml-bypasses-gi-42cbe0 (ref OPS-2183,
sweep conformance-sweep-202611 verdict debt).

## What changed

- `ansible/playbooks/deploy-mcp-verify-script.yml` →
  `ansible/playbooks/archive/deploy-mcp-verify-script.yml` (git mv, commit
  96be0cf9b82) with a RETIRED header recording the reason and the
  git-native replacement path. Option (a) — the card spec's recommended
  option — was taken.
- New job trail:
  `docs/ssot/jobs/infrastructure/2026-12-12-deploy-mcp-verify-script-retire.yml`.

## Why option (a)

`scripts/verify-all-mcp-servers.py` is git-tracked, so
`chaba-repo-sync.timer` already converges it into every exec checkout
through the governed git path. The playbook was a second, ungoverned
delivery channel that wrote into live checkouts — including idc03's
SERVED writer checkout (`chaba-tony-dell`), where a divergent copy could
collide with git-safe-pull/kanban-commit, and a stale controller could
regress the script fleet-wide. Option (b) would have wired drift
detection onto a channel that should not exist; (c) would have kept the
footgun documented rather than removed.

## Verification

- `git ls-files` confirms the script is tracked (repo-sync is the live
  delivery path).
- Zero live references to the playbook outside the verdict JSON and this
  card: nothing in `scripts/`, `systemd/`, `.github/`, `ansible/README.md`,
  SSOT jobs, timers, converge-check CONVERGES, or playbook_registry.
- `playbooks/archive/` is already excluded in `ansible/.ansible-lint`;
  the consuming playbook `audit-mcp-verify.yml` is untouched.
- Pre-commit SSOT validation passed on the new job file.

## How to verify

`git show 96be0cf9b82 --stat`; `ls ansible/playbooks/archive/`;
`grep -rn deploy-mcp-verify-script ansible/playbooks/` shows only the
archived copy.

lessons:
- One-shot converge playbooks that write into git checkouts rot into
  drift debt: if the artifact is git-tracked, repo-sync already owns
  delivery — prefer retiring the playbook over adding drift wiring.
