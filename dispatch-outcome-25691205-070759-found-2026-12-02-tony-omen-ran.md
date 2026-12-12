# dispatch outcome — audit-gap-boot-target-display-manager-dr-2d2274

## What changed

Closed the audit blind spot that let tony-omen sit on `multi-user.target`
(text screen, gdm dead) for ~3 weeks unnoticed. The boot contract is now
declared per host in `docs/ssot/infrastructure/ssot.audit.hosts.yml` and
enforced by BOTH audit engines (they are kept in 1:1 delta-string parity):

- `expected_boot_target` — exact `systemctl get-default` match.
- `expected_display_manager` — `systemctl is-active
  display-manager.service` match (`active`|`inactive`; the alias is
  DM-agnostic). Undeclared = unchecked, so macOS (kk-mac), HAOS
  (michael-ha) and retired idc01 are untouched.

Declarations (verified against live state over ssh before writing):

- Seat hosts — `graphical.target` + `active`: tony-dell, tony-omen,
  macbook (tony-macbook), mn01.
- Declared-headless VPS — `multi-user.target` + `inactive`: idc02,
  idc03, con01.

Files:

- `docs/ssot/infrastructure/ssot.audit.hosts.yml` — new fields per host +
  runner.note documents them; `last_updated` bumped.
- `scripts/audit-hosts.py` — `linux_services()` probes get-default +
  is-active display-manager; `diff_against_ssot()` emits
  `boot target drift: expected X, observed Y` and
  `display-manager.service expected X, observed Y` deltas; `save_to_ssot()`
  records both in `last_observed`.
- `ansible/playbooks/audit-fleet-services.yml` — same two probes in the
  single-round-trip JSON snapshot.
- `ansible/playbooks/templates/service-audit-deltas.j2` — mirrored delta
  block (byte-identical strings).
- `docs/ssot/jobs/infrastructure/2026-12-05-boot-target-display-manager-audit.yml`
  — full trail doc.

## Result / how to verify

- `python3 scripts/audit-hosts.py --host tony-dell --no-ssh` — report
  carries `boot_target: graphical.target`, `display_manager: active`, no
  boot deltas.
- `cd ansible && ansible-playbook playbooks/audit-fleet-services.yml
  --limit tony-dell` — rendered delta list identical to the python report
  (12 == 12, set-equal) — parity preserved.
- Synthetic checks: omen-shaped drift produces both deltas; clean hosts
  produce none; missing probe key falls back to `observed unknown`.
- Next daily audit (or any `audit-hosts.py --all`) will file
  `audit-auto-<host>` deltas on real drift — the omen failure mode now
  surfaces within a day instead of never.

## Known declared drift (needs Tony's call, not a bug)

idc02/idc03/con01 actually boot `graphical.target` — no display-manager
unit is installed, so it is functionally identical to multi-user.target,
but it is not the declared headless contract. First audit run will flag
`boot target drift: expected multi-user.target, observed
graphical.target` on each. Converge with `systemctl set-default
multi-user.target` per host (zero behavioural change) or amend the
declaration — flagged on card comms.

## Out of scope / follow-ups

- No converge playbook added (card proposed the check only); a
  host_vars-driven `systemctl set-default` task in site.yml/base plays
  would prevent rather than detect drift — possible follow-up card.
- ssot.host-software.yml capability layer was the card's other suggested
  home; audit layer chosen because it is the daily drift detector with
  auto-card filing and already owns per-host expected state.

lessons:
- The audit fleet's two engines (audit-hosts.py + audit-fleet-services.yml/j2) must be edited together — delta strings are a parity contract; verify with a same-host run of both and diff the delta lists.
- `systemctl is-active display-manager.service` is the DM-agnostic probe — the display-manager alias resolves to whatever DM is enabled and prints `inactive` (not `unknown`) when no DM unit exists, so `inactive` is a safe headless expectation.
- VPS hosts idc02/idc03/con01 boot graphical.target with zero desktop packages — cosmetic drift the new contract now declares as multi-user.target; expect 3 audit-auto deltas on first run until converged or amended.
- ssot.audit.hosts.yml `hosts:` keys differ from ansible inventory names (macbook↔tony-macbook via ssot_key_map) — declare boot fields on the SSOT key, not the inventory name.
