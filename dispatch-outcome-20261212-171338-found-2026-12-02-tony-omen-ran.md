# Dispatch outcome — audit-gap-boot-target-display-manager-dr-2d2274

Date: 2026-12-12 · Host: mn01 · Branch: dispatch/20261212-171338-found-2026-12-02-tony-omen-ran

## What happened

This card was already implemented by a prior dispatch on 2026-12-05
(commit `9e177a453d8`), but that work was **stranded**: the branch was
pushed to origin yet the auto-merge to master was rejected, the worktree
was GC'd, and merge-sweep lost the session — the commit never landed.
This run recovered and re-landed it.

## What changed (commit `52bdadbbfc2`, not pushed)

Cherry-pick of `9e177a453d8` onto current master, one conflict resolved:

- `docs/ssot/infrastructure/ssot.audit.hosts.yml` — per-host
  `expected_boot_target` + `expected_display_manager` contract fields.
  Seat hosts (tony-dell, tony-omen, macbook, mn01) declare
  `graphical.target` + `active`; declared-headless VPS (idc02, idc03,
  con01) declare `multi-user.target` + `inactive`. idc01 (retired),
  kk-mac (macOS), michael-ha (HAOS) undeclared = unchecked.
- `scripts/audit-hosts.py` — `linux_services()` probes
  `systemctl get-default` + `systemctl is-active display-manager.service`;
  `diff_against_ssot()` emits `boot target drift: expected X, observed Y`
  and `display-manager.service expected X, observed Y`; `save_to_ssot()`
  records both in `last_observed`.
- `ansible/playbooks/audit-fleet-services.yml` +
  `templates/service-audit-deltas.j2` — same two probes in the JSON
  snapshot; Jinja delta block producing byte-identical strings (parity
  contract with the Python engine).
- `docs/ssot/jobs/infrastructure/2026-12-05-boot-target-display-manager-audit.yml`
  — trail doc, amended with a `reland:` section.
- `dispatch-outcome-25691205-070759-...md` — prior run's outcome doc,
  carried along by the cherry-pick.

Conflict resolution: `local-bin` census probes
(local-bin-census-inventory-local-bin-fle-68ebd7) had landed upstream in
the same region of `audit-hosts.py` — kept both probe blocks.

## Verification

- `python3 -m py_compile scripts/audit-hosts.py` — OK.
- `ssot.audit.hosts.yml` parses; all 7 audited Linux hosts carry the
  declarations.
- Jinja2 `env.parse()` on `service-audit-deltas.j2` — OK.
- Live probe from mn01 over ssh (read-only, same commands the audit
  runs): tony-dell/tony-omen/tony-macbook = graphical.target + DM active
  (matches declarations; the omen fix held); idc02/idc03 = graphical.target
  + DM inactive; con01 = graphical.target + DM inactive (via idc03 jump).
- `python3 scripts/audit-hosts.py --host mn01 --no-ssh` — report records
  `boot_target: graphical.target`, `display_manager: active`, zero boot
  deltas (other deltas are pre-existing host noise, unrelated).
- Synthetic `diff_against_ssot` checks: seat-host drift
  (multi-user.target + inactive DM) fires both expected deltas; VPS live
  state vs declared headless fires the boot-target delta; clean host and
  undeclared host (kk-mac) fire nothing.

## Open item (board request raised)

idc02/idc03/con01 boot `graphical.target` but are declared
`multi-user.target` — real drift the new audit will flag on its next run.
Raised board request `vps-boot-target-drift-idc02-idc03-con01-1299f7`
asking Tony: converge hosts via `systemctl set-default multi-user.target`
(recommended, zero behavioral change — no DM unit installed) or amend the
declarations. Until answered the daily audit will report the delta —
that is the check working as designed.

## How to verify

- `git show 52bdadbbfc2 --stat`
- `python3 scripts/audit-hosts.py --host <host>` and inspect the report's
  `boot_target`/`display_manager` fields + deltas.
- Next scheduled audit run should show `boot target drift` deltas only
  on idc02/idc03/con01.

lessons:
- Dispatch branches can be stranded silently: pushed to origin but the
  auto-merge push is rejected and merge-sweep loses the worktree —
  before re-implementing a "done" card, check `git ls-remote origin` for
  the old dispatch branch and cherry-pick it.
- `git cherry-pick -n` leaves no CHERRY_PICK_HEAD — resolve conflicts,
  `git add`, then plain `git commit`; `cherry-pick --continue` errors
  with "no cherry-pick in progress".
- When re-landing old work, diff the touched files against master first:
  upstream probes (local-bin census) landed in the same code region and
  produced the only conflict.
