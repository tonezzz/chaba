---
category: infrastructure
title: Chrome Remote Desktop fleet operations (restart procedure, session anatomy, pitfalls)
---

# CRD fleet operations — learned 2026-12-23/24 (omen artifacts + crash-loop incident)

## Standard restart procedure

Use the governed actuator — never raw `sudo systemctl` over ssh (non-interactive sudo fails on omen/macbook):

```bash
scripts/ansible-run.sh playbooks/unit-lifecycle.yml --limit <host> \
  -e unit_name=chrome-remote-desktop@tony.service -e unit_scope=system \
  -e unit_state=restarted \
  -e unit_lifecycle_apply=true -e card_id=<card>
```

Post-start verification (systemctl-active is NOT sufficient — the
service stays "active" even when the X session crash-loops):

1. `ps aux | grep [X]vfb` (or Xorg dummy) on the host — display server up
2. `DISPLAY=:20 XAUTHORITY=~/.Xauthority xrandr --query` — responds with a mode line
3. `pgrep -f crd-host-overlay` — the fleet overlay chip respawned
4. `journalctl --user -u chrome-remote-desktop` — no repeated
   "Waiting before relaunching" pairs (that's the crash-loop signature)

## Session anatomy (hard-won)

- CRD runs its own X server (Xvfb when
  `CHROME_REMOTE_DESKTOP_USE_XVFB=1`, else Xorg+dummy) and probes it
  with xdpyinfo for max 10s before aborting the launch into a
  SIGTERM + "Waiting before relaunching" loop.
- `~/.chrome-remote-desktop-session` MUST end with
  `exec /usr/bin/dbus-run-session -- /usr/bin/xfce4-session` (after
  unsetting SESSION_MANAGER/DBUS_SESSION_BUS_ADDRESS/XAUTHORITY/
  GNOME_KEYRING_CONTROL/SSH_AUTH_SOCK). NEVER `exec startxfce4` —
  startxfce4 invokes xinit, which collides with CRD's existing server
  ("X server already running on display :20") and crash-loops the
  session. Proven on omen 2026-12-24: a well-meaning "fleet default"
  overwrite of omen's correct session file broke CRD within a day.
  LESSON: before "standardizing" a per-host file in a playbook, diff
  every host's existing version — divergence is sometimes load-bearing.
- xfwm4 compositing is GL-based; on Xvfb the renderer is llvmpipe,
  which xfwm4 reports as unsupported — produces visual artifacts and
  destabilizes the session. The fleet apply script forces
  `/general/use_compositing=false` (the key is `use_compositing`,
  NOT `compositing` — the latter does not exist and silently no-ops).
- xfdesktop in CRD sessions starts degenerate (10x10 offscreen window,
  draws nothing) and xfwm4 compositing swallows root-window backdrops;
  the reliable per-host distinction is `crd-host-overlay.py` (normal
  client window, click-through) — see playbooks/crd-host-wallpaper.yml.
- xwd -root screenshots the virtual display fine for headless
  verification.
- Device-list confusion ("two hosts connect to the same machine") is
  cosmetic: sessions look identical because they are all stock XFCE.
  Registrations live in ~/.config/chrome-remote-desktop/host#*.json —
  verify host_id/private key distinctness there before suspecting
  Google's directory.

## Files/services map

- Service: `chrome-remote-desktop@tony.service` (system scope),
  drop-ins in /etc/systemd/system/chrome-remote-desktop@tony.service.d/
- Host registration: ~/.config/chrome-remote-desktop/host#<hash>.json
- Fleet customization: ~/.local/bin/crd-apply-wallpaper.sh +
  crd-host-overlay.py + ~/.local/share/crd-wallpaper.png, all deployed
  by ansible/playbooks/crd-host-wallpaper.yml (hosts:
  tony-dell:mn01:tony-omen:tony-macbook)
