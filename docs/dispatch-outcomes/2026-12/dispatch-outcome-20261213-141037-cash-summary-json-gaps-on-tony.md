# Dispatch outcome — cash-sources-verify (attempt 2, salvage + live verify)

## What happened

Attempt 1 (idc03, task 20261213-133052) did the full audit and committed
the deliverables on `dispatch/20261213-133052-cash-summary-json-gaps-on-tony`,
but the run died before the branch was pushed — merge-sweep saw
"branch head == base tip" and failed the verified gate. Attempt 1b
(idc03, task 20261213-133423) re-verified and posted comms but was
rate-limited before committing anything.

This run (tony-macbook, task 20261213-141037) salvaged the lost work:

1. Fetched `dispatch/20261213-133052-cash-summary-json-gaps-on-tony`
   directly from the idc03 worktree over ssh
   (`git -c core.sshCommand=ssh fetch ssh://idc03/<worktree-path>` —
   the shared repo config forces `core.sshCommand` to ssh.github.com:443,
   which breaks plain ssh remotes).
2. Cherry-picked both commits onto this dispatch branch — clean apply,
   `cash_positions.py` untouched upstream since the merge-base.
3. Live-verified the patched collector on tony-dell.

## Deliverables (now on this branch)

- `experiments/portfolio-snapshot/live/cash_positions.py` — new
  `gaps[]` entry when the latest TTB M007 `as_of` is >45d old
  ("newer M007s not on gdrive; download from TTB Wealth online").
- `docs/ssot/jobs/lab/2026-12-13-cash-sources-verify.yml` — full
  runbook: BANPUU resolved (Bangchang/BPP amalgamation swap,
  31,900 BANPUU -> 12,199 BANPU retained, not cashed out), M007
  series holes (Jan-Jun-2026 missing, Sep-Nov-2026 not uploaded),
  KTB WealthFolio Apr-2026 vintage, TTB bank flow-only, eToro
  unconfirmed.
- `dispatch-outcome-20261213-133052-cash-summary-json-gaps-on-tony.md` —
  attempt-1's own outcome doc (preserved as the audit trail).

## Live verification (tony-dell, 2026-12-13 14:12 +07)

Copied the patched file to `/tmp/cash_positions_patched.py` on tony-dell
(diff vs live checkout = only the new gap block), ran it with
`~/bank-harvest/venv/bin/python3` — the collector's real env
(rclone gdrive, pypdf decrypt, txns.db, pdf-index.db). Result:
`cash_summary: 7 accounts, 1 sec-brokers, net_cash=2666511.87` and
`~/bank-harvest/cash_summary.json` regenerated with the new gap:

```
- TTB Wealth: latest statement 2026-08-31 is 104d old — newer M007s
  not on gdrive; download from TTB Wealth online
```

gaps[] now has 4 entries; `my_portfolio.py` renders `gaps[:4]` so all
show on Education:My-Portfolio at the next portfolio-my-page run
(~30min timer). The committed code reaches the live checkout via
merge -> master -> chaba-repo-sync -> next daily
portfolio-cash-harvest run (06:45); the JSON is already current because
the verification run wrote it.

## Card state

- Prior board request `cash-summary-gaps-verified-banpuu-resolv-e15235`
  is ANSWERED: Tony — "all four — I will do the app pulls and answer
  eToro" (2026-12-13 13:47). Remaining gaps are Tony's app-side pulls
  (TTB Touch balances, TTB Wealth M007 Sep-Nov + Jan-Jun-2026,
  Krungthai NEXT fresh statements, eToro holdings). No new request
  raised — nothing left for the agent to decide.
- Progress comms posted to the card during this run.

## How to verify

- `ssh tony-dell 'python3 -c "import json;[print(g) for g in
  json.load(open(\"/home/tony/bank-harvest/cash_summary.json\"))[\"gaps\"]]"'`
  — shows the TTB Wealth freshness gap.
- Page Education:My-Portfolio cash section shows 4 gap lines.
- After merge: `git log --oneline origin/master --
  experiments/portfolio-snapshot/live/cash_positions.py`.

lessons:
- Dispatch runs that die before finish leave commits stranded in the
  per-host worktree — salvage via `git -c core.sshCommand=ssh fetch
  ssh://<host>/<worktree-path> <branch>`; the shared chaba gitconfig
  forces core.sshCommand to ssh.github.com:443 and breaks plain ssh
  fetches without the override.
- merge-sweep's verified gate checks the pushed branch, not the
  worktree — "nothing committed" can mean "committed but never
  pushed"; check the runner host's worktree before re-doing work.
- Live-verify collectors by copying the patched file to /tmp on the
  job host and running the service's own venv python — writes the
  real output JSON, which is what the timer does anyway.
