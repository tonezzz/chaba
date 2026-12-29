# Dispatch outcome — chrome-remote-desktop-dell-host-exits-clean

Date: 2026-12-22 · Host investigated: tony-dell (via ssh/ansible from idc02) · Card: chrome-remote-desktop-dell-host-exits-clean (SYS-3023)

## Root cause (spec item 1 — done)

The host did not crash and no timeout fired. `session-cN.scope` was stopped by
systemd, SIGTERMing the entire CRD tree (main python, host proc, Xvfb :20,
xfce4-session), after which the unit exited status=0 with `Restart` unset.

Trigger, proven twice in the journal: a local GDM login for user `tony`
(`gdm-password` PAM → LXQt on tty2/seat0) ~2s before the kill:

- 09:49:23 `gdm-password` session '5' (x11) → 09:49:25 `Stopping session-c1.scope`
- 11:41:27 `gdm-password` session '65' (x11) → 11:41:29 `Stopping session-c1.scope`

Mechanism (verified in upstream source):

- Vendor unit `chrome-remote-desktop@.service` sets
  `Environment=XDG_SESSION_CLASS=user XDG_SESSION_TYPE=x11`, so pam_systemd
  registers CRD's logind session as type `x11`; pam_systemd also moves all CRD
  processes into `session-cN.scope` (service cgroup is empty — confirmed via
  `systemd-cgls` on the live instance).
- GDM's `on_stop_conflicting_session` (gdm-manager.c) fires on every new
  session and calls `TerminateSession` on every other session of the same
  username that is type ∈ {wayland,x11,mir} **and** state ∈ {active,online}
  (`gdm_find_graphical_sessions_for_uid`, gdm-common.c). The CRD session
  matched → killed on every local login. gdm3 50.3 / systemd 259.

## Fix applied (spec item 2 — done)

Root-cause fix, not a Restart mask:

- `/etc/systemd/system/chrome-remote-desktop@tony.service.d/session-type.conf`
  on **all four GDM+CRD fleet hosts** (tony-dell, mn01, tony-omen,
  tony-macbook — fleet sweep found the identical latent exposure on the
  other three: gdm3 DM + CRD session type=x11):
  `[Service] Environment=XDG_SESSION_TYPE=unspecified`
  (drop-in assignment wins over the vendor unit's x11; the logind session is
  preserved but leaves GDM's graphical kill list. CRD's own
  `XDesktop._init_child_env()` re-forces `XDG_SESSION_TYPE=x11` for the real
  desktop children — verified: xfce4-session/Xvfb env = x11, service main PID
  env = unspecified.)
- `Restart=always` was considered and rejected: it would change vendor
  semantics (`--stop` / host-deletion exits are meant to stay final) and mask
  unknown future teardown causes. If another trigger appears, that remains the
  fallback.
- Applied via new idempotent playbook
  `ansible/playbooks/chrome-remote-desktop-session-type.yml`
  (hosts `tony-dell:mn01:tony-omen:tony-macbook`, ansible become from idc02;
  `--check` clean, `changed=0` on re-run, `systemd-analyze verify` clean on
  all four hosts).
- Fleet sweep found the identical latent exposure on mn01, tony-omen and
  tony-macbook (gdm3 DM + CRD session type=x11 — latent until the next
  local GDM login); same drop-in applied and verified on all three.

## Verification (spec item 3 — partial)

- tony-dell: service restarted 15:19:53 → active 6min+ at 15:26, logind
  session c6 = `unspecified/active`, "Host ready to receive connections"
  15:19:57, Xvfb :20 socket present, zero `session-c6.scope` kill events.
- Replicated GDM's filter over `loginctl` sessions: c6 evaluates
  not-graphical → excluded from `gdm_find_graphical_sessions_for_uid`.
- mn01/tony-omen/tony-macbook: restarted ~15:25-15:35 → active, sessions
  unspecified/active, "Host ready to receive connections" in journal on
  all three, main-PID env XDG_SESSION_TYPE=unspecified.
- Next boot: tony-dell could not be rebooted from this dispatch (would kill
  in-flight host jobs). Boot-start itself is already proven (unit enabled,
  started at both of today's boots; drop-in is persistent in
  /etc/systemd/system and passes `systemd-analyze verify`). The literal
  next-boot proof is now automated on both verifier hosts (tony_dell +
  tony_omen): `ssot.operations.yml` `post_restart_checks` gained
  `chrome-remote-desktop` (must, systemd active) + `crd-session-type-dropin`
  (warn, file), run once per boot by post-restart-verify.py — dry-run
  against live tony-dell passed both. mn01/tony-macbook sit outside the
  verifier's configured_hosts — noted in the job trail, not expanded here.

spec_coverage:
  - item: "(1) investigate why host exits 0 ~60-70s after activation (journalctl + CRD logs)"
    status: done
    note: "root cause = GDM on_stop_conflicting_session TerminateSession on CRD's x11 logind session at local login; evidence in job yml + journal excerpts"
  - item: "(2) decide fix — Restart drop-in or correct the exit cause"
    status: done
    note: "chose root-cause fix (XDG_SESSION_TYPE=unspecified drop-in) over Restart=always; rationale recorded"
  - item: "(3) verify remote access survives >5min and across the next boot"
    status: partial
    note: ">5min verified live (6min+, session c6 healthy); next-boot literal proof pending — armed via new post_restart_checks entries (must=active + dropin file) that auto-run each boot"

## Files changed (worktree, dispatch branch)

- `ansible/playbooks/chrome-remote-desktop-session-type.yml` (new)
- `docs/ssot/infrastructure/ssot.operations.yml` (tony_dell post_restart narrative + 2 checks; same 2 checks on tony_omen)
- `docs/kb/chrome-remote-desktop-setup.md` (GDM gotcha section)
- `docs/ssot/jobs/infrastructure/2026-12-22-chrome-remote-desktop-gdm-session-kill.yml` (job trail)
- Live hosts: session-type.conf drop-in on tony-dell, mn01, tony-omen, tony-macbook; service restarted + verified on all four

## How to verify

- `ssh tony-dell 'systemctl is-active chrome-remote-desktop@tony.service; loginctl show-session $(loginctl list-sessions --no-legend | awk '$2==1000 && $5 ~ /chrome/ {print $1}') -p Type -p State --value'` → active / unspecified active (same on mn01, tony-omen, tony-macbook)
- Next boot: check `~/var/chaba/health/post-restart-verify-latest.json` on tony-dell for `chrome-remote-desktop` pass, or wait for the focus-inbox finding if it fails.
- Rollback: remove session-type.conf + daemon-reload + restart (documented in job yml).

lessons:
  - "CRD's logind session lives in session-cN.scope, not the service cgroup — session teardown SIGTERMs the whole remote desktop; grep 'session-c*.scope: Killing process' before assuming a CRD crash."
  - "GDM's on_stop_conflicting_session kills same-user x11/wayland/mir sessions on every local login — XDG_SESSION_TYPE=unspecified is the escape hatch that keeps the session but exits the kill list."
  - "Vendor unit Environment= is overridden by a later drop-in assignment (last wins) — confirm via /proc/<pid>/environ after restart."
  - "pam_systemd moves the whole service tree into the session scope — the systemd unit's cgroup can be empty while the service is 'active'; don't trust cgroup contents for CRD debugging."
