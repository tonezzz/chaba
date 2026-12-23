# Dispatch outcome — jobs-render-live-unit-drift-remediation

Card: jobs-render-live-unit-drift-remediation · Branch:
dispatch/25691205-155047-first-run-of-scripts-ops-jobs- (2 commits,
not pushed — dispatcher merges)

## What changed

**Repo (committed on dispatch branch):**
- `docs/ssot/infrastructure/ssot.jobs.yml`: added `condition_path:` to
  all 5 `devin-taskdir-prune` entries (live units on
  tony_dell/tony_omen/mn01/macbook already carried the guard —
  byte-verified); codified `devin-summaries-sync`'s live throttle
  `--max-writes 5 --write-delay 2` on tony_omen.
- Re-rendered `systemd/generated/` + `docs/ssot/generated/jobs.*.yml`
  (catalogs were stale since 973ac02a459 — 6 repo FAILs fixed).
- Evidence doc: `docs/ssot/jobs/infrastructure/2026-12-05-jobs-render-live-unit-drift-remediation.yml`.

**Hosts (render-jobs --ids --install via shipped payload, orphans rm'd):**
- idc03: chaba-jobs.{service,timer} orphans removed; taskdir-prune re-installed.
- tony_omen: devin-cli-summaries-prune + flood-alert orphan files removed
  (prune timer was ACTIVE — disabled first); opencode-models-verify installed.
- tony_dell: ansible-converge-check + opencode-models-verify installed.
- con01: chaba-system-report + jev-bench + opencode-models-verify installed.
- mn01/macbook: manifest fix only, no host writes (verified byte-match).

## Result

`jobs-render-drift.py`: **27 FAIL -> 2 FAIL**. The 2 remaining are
idc02+idc03 `opencode-models-verify.timer` — dead since deploy
(unparseable `*:*:MM:00` OnCalendar; manifest already fixed but never
installed). Reviving starts the hourly auto-toggling probe on the two
public VPS — a sibling dispatch explicitly deferred this to Tony, so I
raised a board request on the card (still unanswered at session end).
Everything else is green; 74 WARNs are the pre-existing
declared-but-not-installed class owned by audit-fleet-services.

## Notable findings

- Ghost timers: opencode-models-verify.timer was loaded+firing on
  dell/omen/con01 since 07:39 with unit FILES absent — file-presence
  probes can't see in-memory units.
- `scripts/devin/cli-summaries-prune.py` exists only as an UNTRACKED
  file on tony-omen's checkout (never committed anywhere); its orphan
  units are now removed. If the weekly prune is wanted it needs a
  codify card.
- noul-gate endpoint timed out (fail-open); ops were reversible
  rendered-artifact converges.

## How to verify

```
python3 scripts/ops/jobs-render-drift.py   # expect 2 FAIL (pending decision)
systemctl --user list-timers opencode-models-verify.timer  # on each host
```

## Lessons

- File-presence drift probes miss ghost units: a deleted unit file
  keeps firing from systemd's in-memory state until daemon-reload —
  WARN "not installed" can hide a live timer.
- render-jobs.py --ids --install writes the .service+.timer pair —
  it can arm a missing .timer as a side effect of fixing a .service.
- condition_path: in ssot.jobs.yml only became renderable in
  973ac02a459 — codify sweeps before that silently dropped the guard.
- dispatch worktrees aren't on remote hosts: ship render-jobs.py +
  manifest to /tmp/<dir> and run --manifest/--host/--ids --install.
