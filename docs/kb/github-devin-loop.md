# GitHub ↔ Devin loop — how code lands on master (2026-12-22)

Card: `github-devin-integration-connect-app-aut-06c2e0` (DEV-1730).

## The pipeline

```
card/dispatch/devin-session → branch → PR → ci-gate + Devin Review → merge
```

- **PRs are now the merge path for everything except fleet plumbing.**
  Ruleset `master-pr-ci-gate` (id 30188987) on `~DEFAULT_BRANCH` requires
  a pull request before merge AND the `ci-gate` status check.
- **`ci-gate`** (`.github/workflows/ci-gate.yml`) runs
  `node scripts/ssot-validate-all.mjs` on every PR and every master push.
  It exists because every other workflow is path-filtered — a filtered
  check can never be "required" (PRs that touch no watched path would
  never report it and become unmergeable).
- **Devin Review** auto-reviews every PR "originated by Devin" on every
  push once the PR is ready (account-wide rule, Settings → Review).
  `/devin review` on any open PR triggers a one-off; `/devin <prompt>`
  starts/steers a session from the PR.
- **PR template:** `.github/PULL_REQUEST_TEMPLATE/devin_pr_template.md`
  is Devin's first-choice template — it asks for card link, producer +
  consumer verification evidence (OPS-0731 rule), and deploy/propagation
  notes. Human PRs still get `pull_request_template.md`.

## Who can push master directly

Deploy-key bypass (blanket — repo rulesets cannot target individual
deploy keys): **all 7 repo deploy keys bypass** the ruleset. That covers
the two real master-pushers:

- idc03 served checkout `kanban-commit.timer` (~15 min) — key
  `id_chaba_deploy`, registered on GitHub as "tony-macbook" (id 166072417)
- tony-dell `merge-sweep.py` — key `~/.ssh/id_ed25519` = "tony-dell-id_ed25519"
  (id 161937123)

Everything else — user PATs, web UI, Devin GitHub App pushes — must go
through a PR with green `ci-gate`. First post-ruleset kanban-commit push
verified 2026-12-22 12:01 (+07).

If a fleet push ever gets rejected, the credential isn't a deploy key —
check which remote/ssh identity it used (`git remote -v`, `ssh -G`).

## Cloud sessions

- Devin Cloud environment blueprint for `tonezzz/chaba` exists
  (`blueprint-version-ebb76756229a41ee97ef47fa030601b0`, build verified
  2026-12-19): pip pyyaml + npm install on init; knowledge entries cover
  ssot-validate, the board-api write door, and no-direct-master-push.
- `scripts/devnest/devin_cloud_runner.py` launches cloud sessions with
  quota guardrails; `devin --cloud -p` works ad-hoc.
- Cloud sessions cannot reach tailnet hosts or vault secrets — host
  mutation stays on local lanes (ansible-first rule still applies).

## Authorship

Session PRs author as `devin-ai-integration[bot]` unless the user sets
Devin Settings → Preferences git-author mode + links their GitHub
account (Settings → Connections). Set 2026-12-22 — verify on the next
session PR.

## Steering work from GitHub

Convention for agents and Tony: on any open PR, a comment starting with
`/devin <prompt>` starts or continues a Devin session with the PR as
context (`/devin review` = one-off review; `/devin fix X` = session
work). Prefer this over card-comms round-trips for PR-scoped feedback —
the session that owns the PR usually receives the comment directly.
Requires write access on the repo and a linked GitHub account.

## Failure modes seen / avoided

- Required-check footgun: never require a path-filtered workflow's
  check — it silently blocks unrelated PRs. `ci-gate` is the only
  unconditional check; add new required checks only if they also run
  on every PR.
- `merge` commits are disabled repo-wide — use squash (the MCP
  `merge_pull_request` default `merge` will 405).
- `gh` CLI is not installed on fleet hosts — use the github MCP
  server or REST via `~/.config/secrets/github-mcp.env` on tony-dell.
