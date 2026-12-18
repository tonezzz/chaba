# dispatch outcome — gmail-oauth-token-expires-every-7-days-t-a91796 (attempt 3)

Card: `gmail-oauth-token-expires-every-7-days-t-a91796` (AUD-2619)
Branch: `dispatch/20261218-170505-two-workstreams-1-monitor-code`
Commit: `5fc9a7d0b6f` — docs(gmail): record gmail-token-watch install evidence
Host: con01

## Situation found

This is a RE-DISPATCH of already-delivered work. Attempt 2
(dispatch 20261218-162224, tony-omen) implemented the full monitor —
`scripts/ops/gmail-token-watch.py`, `gmail-token-watch` declared on
idc03+tony_dell in ssot.jobs.yml, rendered units committed, 11 unit
tests, trail doc — merged as `345af4ae` at 16:36, verified, auto-closed
16:49. Tony re-queued the card at 16:59; this run's job was to find and
close the remaining gap.

The gap: **the tony_dell leg was declared but never installed.** idc03
got its units ~16:51 via a post-merge ansible jobs-units-converge run;
tony_dell had the script (repo-sync had pulled it) but no
`~/.config/systemd/user/gmail-token-watch.*` and no timer. deploy-window
can never pick this card up (no `verify.deploy_hosts` block) and
ansible-converge-check would not have run until 07:17 next day —
jobs-render-drift would have flagged declared-but-absent until then.

## What this run did

1. Verified live state on both hosts over ssh:
   - idc03: `gmail-token-watch.timer` active since 16:52:06, next elapse
     2026-12-19 06:51:47 +07; live probe `ok — token refreshes
     (tonezzzz@gmail.com)`, rc=0.
   - tony_dell: timer absent; live probe of the script already green
     rc=0 (script + real token slot both fine — only the unit was
     missing).
2. Installed the dell leg via the sanctioned path:
   `ansible-playbook playbooks/jobs-units-converge.yml --limit tony-dell
   -e jobs_units_apply=true` from this worktree's `ansible/`. A prior
   `--check --diff` showed gmail-token-watch.{service,timer} as the
   ONLY drift across 148 rendered timers — apply copied both units,
   daemon-reload, `enable --now`. Timer active since 17:14:22 +07,
   next elapse 2026-12-19 06:58:07 +07. Play recap: 0 problems.
3. Re-verified the spec's acceptance legs:
   - Simulated expiry (bogus token file, con01): `FINDING token-dead
     [high]`, rc=1. Missing file: `FINDING token-missing [high]`, rc=1.
   - `--selftest` 6/6 fixture legs green.
   - Live token on both hosts: green, rc=0, 0 findings.
   - `jobs-render-drift.py --hosts tony_dell,idc03`: zero findings for
     gmail-token-watch (30 pre-existing orphan-unit FAILs on those
     hosts — units for jobs moved off dell/idc03; orphan prune is
     opt-in, unrelated to this card).
4. Updated `docs/ssot/jobs/ops/2026-12-18-gmail-token-watch.yml`
   `deployment:` section with the install evidence (the commit above).
5. Board hygiene: commented on `gmail-auth-health-timer` (superseded —
   safe to close) and `gmail-oauth-publish-consent-screen` (publish
   confirmed done per Tony's 13:47 answer — safe to verify-close).

## Workstream 2 — durable fix (recorded, no code needed)

Path chosen = **publish the OAuth consent screen** — already actioned:
Tony answered `published` on card `gmail-oauth-publish-consent-screen`
request `publish-the-oauth-consent-screen-for-gcp-67fe61` at 13:47, and
answered this card's own request the same way at 16:37. Recorded in the
trail doc (`workstream-2 decision:`), ssot.secrets.yml ada-gmail-token
note, and card comms. Caveat stands: the live grant was minted
2026-12-15 under Testing mode and may still die ~2026-12-22 — the watch
is the verification lane; if it fires token-dead, one manual
`scripts/ada/gmail-auth.py` run mints a durable post-publish grant.
Automated re-consent stays manual (interactive Google login).

## How to verify

- `systemctl --user list-timers gmail-token-watch.timer` on idc03 and
  tony-dell — both active, next elapse ~06:51/06:58 +07 daily.
- `python3 scripts/ops/gmail-token-watch.py --no-alert` in
  `~/CascadeProjects/chaba` on either host — expect `ok — token
  refreshes`, rc=0.
- First scheduled runs tomorrow morning; `persistent=true` catches up
  if a host was off. job-health-sweep sees rc=1 on dead/missing/blind.

lessons:
- Job cards WITHOUT a `verify.deploy_hosts` block are invisible to
  deploy-window — post-merge unit install then depends on the daily
  ansible-converge-check (07:17) or a manual jobs-units-converge run.
  Dispatch close-out should either add verify.deploy_hosts or run the
  converge itself for job cards.
- jobs-units-converge --check --diff is a safe scoped probe before
  applying — on tony-dell it proved gmail-token-watch was the only drift
  in 148 timers, making the apply zero-risk.
- jobs-render-drift host probe separates concerns cleanly: our job
  showed zero findings while 30 pre-existing orphan-unit FAILs (jobs
  moved off-host, prune opt-in) remain — don't conflate the two.
- Re-dispatch of an already-merged card: check card comms + git log
  FIRST — attempt 2 had already delivered everything; this run only
  needed the missing install leg, not reimplementation.
