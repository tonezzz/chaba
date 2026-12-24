# Dispatch outcome — generalize desktop session repair (DISPLAY/XAUTHORITY autodetect)

Card: `generalize-desktop-session-repair-displa-66a5a4` (OPS-1575). Worktree only; no commit/push/deploy.

## What changed

- **`ansible/files/screen-blank-seat.sh` (new)** — self-probing oneshot that
  re-detects the active graphical seat session on every run: `loginctl
  list-sessions` (non-greeter, x11/wayland, prefer Active+seat0) → session
  `VTNr` → match the X server's controlling TTY (`ps -o tty=` vs
  `tty<VTNr>`, socket→pid via `ss -xlp`) → Xauthority candidates (server
  `-auth` flag, `/run/user/<uid>/gdm/Xauthority`, `~/.Xauthority`) → every
  pair verified with `xset q` before applying `xset s 900 / blank / -dpms`.
  `--probe` mode prints key=value facts read-only; stale `/tmp/.X<n>-lock`
  files are reported when no pair verifies. No-ops cleanly with no session.
- **`ansible/playbooks/host-login-screen.yml`** — the tony-dell seat play now
  runs the same probe as a read-only task (works in `--check`), parses
  `key=value` facts, and uses probed display/Xauthority for the drift check.
  The deployed `screen-blank-seat.service` is now just
  `ExecStart=%h/.local/bin/screen-blank-seat.sh 900` — zero hardcoded
  DISPLAY/XAUTHORITY/uid. Play-1's embedded `screen-timeout-daemon.sh` also
  de-hardcoded: displays discovered from `/tmp/.X11-unix` sockets (+`$DISPLAY`,
  static fallback) and `/run/user/$(id -u)` instead of uid 1000.
- **`docs/ssot/ssot.mysystem.home.yml`** — corrected the stale "seat :1 on
  vt7" description (real session is seat0 tty2 on :0; :1 is the root GDM
  display) and noted the self-probing timer.
- **`docs/ssot/jobs/ops/2026-12-01-seat-session-autodetect.yml` (new)** —
  full trail: findings, ans-fleet review, verification, follow-ups.

## ans-fleet fix_session.sh review

ans-fleet was consolidated into `chaba/ansible` (OPS-1573) but
`fix_session.sh`/`.yml` were **untracked** debug scripts on tony-dell — they
were never committed and are not in this tree (couldn't inspect them from
the worktree). Their concern class (stale X locks, Xauthority discovery) is
covered by the new design: all candidates are `xset q`-verified, greeter/root
displays excluded, stale locks logged. `--probe` replaces the inspect role.
If it held extra checks (e.g. lock removal), they'd need re-deriving before
ans-fleet is archived — flagged in the job doc.

## Verification (all live, read-only unless noted)

- `screen-blank-seat.sh --probe` on all three hosts: tony-dell →
  `session=31 :0 /run/user/1000/gdm/Xauthority` (matches old constants);
  mn01 → wayland session, correctly reports xset n/a; tony-omen → no seat
  session, clean exit.
- Apply-path test on tony-dell (`bash -s 900` via ssh stdin): applied 900s
  blank on `:0` — identical to what the existing timer enforces.
- `ansible-playbook --check --diff` run from the tony-dell controller
  against these files: tony-dell → probe detected session 31 `:0`,
  `timeout=900 dpms_enabled=0` matches, units active/enabled, `changed=0`;
  mn01 play-1 → `changed=0`, no failures.
- `bash -n` clean on the script and embedded daemon; YAML parses;
  `--syntax-check` passes except `community.general` collection absent on
  the tony-omen ad-hoc controller (present on tony-dell, the real one).

## How to verify / next step

- Read-only preflight: `cd ansible && ansible-playbook -i inventory/hosts.yml
  playbooks/host-login-screen.yml --check --diff --limit tony-dell`
  (controller = tony-dell; needs `~/.config/secrets/ansible-vault-password`).
- Converge when approved: same command with
  `-e login_screen_apply=true` — installs the script + updated units;
  idempotent, timer reapplies every 15 min.
- Reuse for omen/mn01 seats: widen the seat play's `hosts:`/assert — both
  already enforce 900s via the play-1 daemon, so it's optional hardening.

lessons:
- loginctl `Display` is empty for X11 sessions — match the X server
  process TTY (`ps -o tty=`) to the session `VTNr`; its `-auth` cmdline
  flag names the right Xauthority.
- `loginctl list-sessions` columns: SESSION UID USER SEAT LEADER CLASS TTY
  IDLE SINCE — SEAT is field 4, TTY field 7 (easy to misparse).
- Wayland seat sessions (mn01) have no xset target — idle-delay/dconf is
  the blanking path; don't force X11 assumptions.
- ansible-playbook can't run from tony-omen (no vault password file,
  community.general missing) — run --check from the tony-dell controller
  checkout with the worktree's files copied to /tmp.
