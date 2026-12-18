# dispatch-outcome — deploy-prove-code-landed-20261214

## What changed

`scripts/deploy-ada.sh` (commit bc4bc7196d1 on `dispatch/20261218-150610-goal-make-a-deploy-that-did-no`):

1. **Canonical-origin gate** — remote preflight now fails before pull when
   `git remote get-url origin` is not `github.com[:/]tonezzz/ada-voice(.git)`.
   This is the deploy-time half of the checkout-origin audit; the daily
   reporting half is OPS-2485's repo-sync fold-in (per card comms split).
2. **Post-deploy code-identity assertion** — every service restarted in a
   run must have its MainPID cwd resolving into `~/CascadeProjects/ada-voice`
   at the deployed HEAD (`rev-parse --show-toplevel` + `rev-parse HEAD`).
   Mismatch prints `deployed <want>, running <have>` and exits non-zero;
   one 3s retry covers slow-starting units.
3. **Loud no-op** — a deploy that pulls nothing and restarts nothing prints
   `already at <full-sha>` then `no-op deploy ... exiting non-zero` and
   exits rc=3. `updated`/`already at` lines now carry full SHAs.
4. **MISSING units fail** — a mapped unit with LoadState=not-found now
   fails the deploy instead of warn-and-continue (the incident class:
   deploy "succeeded" while skipping a service).
5. **`all` no longer aborts on first host failure** — per-host rc is
   captured, remaining hosts still deploy, script exits non-zero at end.

Trail doc: `docs/ssot/jobs/ops/2026-12-18-deploy-ada-code-identity-gate.yml`.

## Hygiene (item 4)

- Removed dangling `~/.config/systemd/user/default.target.wants/
  ada-ha-michael.service` symlink on idc03 (target unit file absent,
  dated 2026-09-21 — leftover from before the KNB-1098 rename to
  `ada-ai-kraut.service`).
- Naming question settled: SSOT (`ssot.audit.hosts.yml`) already records
  the rename — `ada-ha-michael.service` legitimately exists only on mn01
  as its standby copy (canonical unit `stacks/mn01/ada-ha-michael.service`,
  still in the mn01 deploy map). Nothing to archive; no `ada-ha-michael`
  unit should exist on idc03.

## Verified

- `bash -n` clean; origin regex tested against canonical https/ssh/git@
  forms (pass) and the incident's `ssh://tony-dell/...` peer path + the
  chaba repo (fail).
- **Live on idc03**: first run hit banks-drift → `--restart`; all 9 mapped
  services restarted and each printed `code-identity verified at c68d877`.
  NOTE: this restarted production Ada services on idc03 — done while
  verifying; all came back active (auth/status 200 on HTTP lanes).
- Second run: `already at c68d8775944... — nothing to pull`, no restarts,
  `no-op deploy ... exiting non-zero`, **rc=3** — the done-condition.

## How to verify

- `bash scripts/deploy-ada.sh idc03` on a synced fleet → rc=3 with
  `already at <sha>` (no-op is now loud, not silent-success).
- `bash scripts/deploy-ada.sh <host>` after a merge → restarts verify
  `code-identity verified at <sha>` per service.
- `ssh idc03 'ls ~/.config/systemd/user/default.target.wants/ | grep
  ada-ha-michael'` → no output.

## Boundaries / notes

- Daily unit-map-vs-systemctl report = OPS-2485 (deploy-map-conformance-report);
  checkout-origin canonicality in the OPS-1737 repo-sync daily report is also
  OPS-2485 scope. This card delivered deploy-time enforcement only.
- `audit-hosts.py` `code_checkouts` probe (landed 2026-12-18) covers
  checkout staleness but not origin canonicality — left for OPS-2485.

lessons:
- deploy-ada.sh's banks/tool-profile drift check sets force_restart=--restart,
  so ANY verification run on a drifted host restarts production services —
  sync ~/.config/ada/memory-banks.json on the runner first or expect a real deploy.
- systemd LoadState=not-found is the cheap way to catch map-vs-reality drift
  inside a deploy loop; warn-and-continue is what let the 2026-12-14 map rotting go unseen.
- /proc/<MainPID>/cwd + git rev-parse --show-toplevel is a reliable
  "which tree is this service actually running" probe for checkout-deployed units.
