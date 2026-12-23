#!/bin/bash
# gev-workspace-guard — keep the GEV cast window alive only while the
# local X session (:0) exists. At the gdm greeter there is no X server,
# so gev-workspace's Chromium launch crash-loops every 15s
# (22k+ restarts, timer-alert noise). This guard stops the unit cleanly
# when X is gone and starts it again when the session returns.
if DISPLAY=:0 XAUTHORITY=/run/user/1000/gdm/Xauthority timeout 5 xdpyinfo >/dev/null 2>&1; then
  systemctl --user start gev-workspace.service
else
  systemctl --user stop gev-workspace.service
fi
